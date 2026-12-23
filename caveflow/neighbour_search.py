"""Find fresh triangulated features near pairs of supported points on one connected mesh."""
import argparse
import csv
from pathlib import Path
import shutil

import numpy as np

from .recovery_mesh import get_mesh, read, sha, write
from .refine_evidence import require
from .wide_verify import fit


def closest(point, triangles):
    """Exact point-to-triangle distance, including boundary segments."""
    a, b, c = triangles.transpose(1, 0, 2)
    normal = np.cross(b-a, c-a)
    normal /= np.linalg.norm(normal, axis=1)[:, None]
    foot = point - np.sum((point-a)*normal, axis=1)[:, None]*normal
    inside = np.ones(len(a), bool)
    for p, q in ((a,b), (b,c), (c,a)):
        inside &= np.sum(np.cross(q-p, foot-p)*normal, axis=1) >= -1e-12
    options = []
    for p, q in ((a,b), (b,c), (c,a)):
        t = np.sum((point-p)*(q-p), axis=1)/np.sum((q-p)**2, axis=1)
        options.append(p + np.clip(t, 0, 1)[:, None]*(q-p))
    options.append(foot)
    options = np.array(options)
    dd = np.linalg.norm(options-point, axis=2)
    dd[-1, ~inside] = np.inf
    i, j = np.unravel_index(dd.argmin(), dd.shape)
    return int(j), options[i,j], float(dd[i,j])


def face_graph(faces, triangles):
    """Distance over shared edges only. A vertex touch or nonmanifold edge can't link faces."""
    from scipy.sparse import coo_matrix
    edges = np.sort(faces[:,[[0,1],[1,2],[2,0]]].reshape(-1,2), axis=1)
    _, count = np.unique(edges, axis=0, return_counts=True)
    ordered = np.lexsort((edges[:,1],edges[:,0]))
    starts = np.cumsum(count)-count
    i = starts[count == 2]
    left, right = ordered[i], ordered[i+1]
    mid = triangles[:,[[0,1],[1,2],[2,0]]].mean(axis=2).reshape(-1,3)[left]
    a, b = left//3, right//3
    centres = triangles.mean(axis=1)
    w = np.linalg.norm(centres[a]-mid, axis=1)+np.linalg.norm(centres[b]-mid, axis=1)
    return coo_matrix((w,(a,b)),shape=(len(faces),)*2).tocsr()


class Neighbourhood:
    def __init__(self, vertices, faces, anchors, radius):
        from scipy.sparse.csgraph import dijkstra
        from scipy.spatial import cKDTree
        self.radius = radius
        self.anchors = np.asarray(anchors, float)
        self.centre = self.anchors.mean(0)
        distances = np.linalg.norm(vertices-self.centre, axis=1)
        ids = np.flatnonzero(np.all(distances[faces] <= radius+.3, axis=1))
        tri = vertices[faces[ids]].astype(float)
        edges = np.roll(tri,-1,axis=1)-tri
        valid = (np.linalg.norm(np.cross(edges[:,0],edges[:,1]),axis=1)>1e-10)
        self.ids, self.tri = ids[valid], tri[valid]
        require(len(self.tri)>0, 'No local mesh')
        self.centres = self.tri.mean(1)
        self.index = cKDTree(self.centres)
        self.margin = float(np.linalg.norm(self.tri-self.centres[:,None], axis=2).max())
        self.snaps = [self.snap(x) for x in self.anchors]
        nodes = [s[0] for s in self.snaps]
        graph = face_graph(faces[self.ids], self.tri)
        self.paths = dijkstra(graph,directed=False,indices=nodes)
        self.separation = float(self.paths[0,nodes[1]])
        self.connected = (self.separation <= radius and max(s[2] for s in self.snaps) <= .04
                          and np.linalg.norm(self.anchors[1]-self.anchors[0]) >= .05)

    def snap(self, xyz):
        distance, _ = self.index.query(xyz)
        ids = self.index.query_ball_point(xyz,distance+self.margin+1e-9)
        j, location, gap = closest(xyz, self.tri[ids])
        return ids[j], location, gap

    def inspect(self, xyz):
        j, foot, gap = self.snap(xyz)
        a, b = self.anchors
        height = np.linalg.norm(np.cross(xyz-a,b-a))/max(np.linalg.norm(b-a),1e-12)
        path = float(self.paths[:,j].min()+np.linalg.norm(foot-self.centres[j]))
        ok = (self.connected and gap <= .04 and path <= self.radius and height >= .05
              and np.linalg.norm(xyz-self.centre) <= self.radius)
        return dict(eligible=bool(ok), face=int(self.ids[j]), gap_m=gap, foot=foot.tolist(),
                    height_m=float(height),path_m=path if np.isfinite(path) else None)


def verify_results(root):
    receipt = read(root/'receipt.json')
    require(all(sha(root/f) == h for f,h in receipt['outputs'].items()), 'Changed '+root.name)
    return receipt


def run(working, matches, probe, search, verified, out, radius=.8):
    require(not out.exists() and all(not out.resolve().is_relative_to(p.resolve())
            for p in (working,matches,probe,search,verified)) and .2 <= radius <= 2 and
            shutil.disk_usage(next(p for p in out.resolve().parents if p.exists())).free/2**30 > 52,
            'Check radius, free space and fresh output')
    sr = verify_results(search)
    vr = verify_results(verified)
    pr = verify_results(probe)
    model = read(working/'surface.json')
    require(vr['search']==sha(search/'receipt.json') and sr['matches']==sha(matches/'match.json')
            and sr['probe']==sha(probe/'receipt.json') and pr['matches']==sr['matches']
            and sha(matches/'rays.npz')==read(matches/'match.json')['rays']
            and all(sha(working/k)==h for k,h in model['outputs'].items()), 'Wrong version')
    v,_,f = get_mesh(working/'supported.ply')
    prev = {p['track']:p for p in read(verified/'predictions.json')}
    data = dict(np.load(matches/'rays.npz'))
    base = dict(np.load(probe/'probe.npz'))
    old = read(search/'search.json')
    with (verified/'groups.csv').open(encoding='utf-8') as stream:
        groups = [r for r in csv.DictReader(stream) if r['unit']=='cell' and int(r['supported'])==2]
    require(groups, 'No cells with two supported points')
    valid = base['valid_A'] & base['valid_B']
    valid[list(prev)] = False
    estimates = .5*(base['A']+base['B'])
    counts = np.bincount(data['track'])
    manifest = []
    requests = []
    for row in groups:
        seeds = list(map(int,row['points'].split()))
        anchors = np.array([prev[k]['proposal'] for k in seeds])
        patch = Neighbourhood(v, f, anchors, radius)
        nearby = np.flatnonzero(valid & (np.linalg.norm(estimates-patch.centre,axis=1) <= radius))
        details = []
        selected = []
        positions = list(anchors)
        for i in sorted(nearby,key=lambda k:(-counts[k],int(k))):
            ix = np.flatnonzero(data['track']==i)
            views = [(data['centre'][j],data['projection'][j],data['uv'][n])
                     for n,j in zip(ix,data['image'][ix])]
            x = fit(estimates[i],views)
            info = patch.inspect(x)
            if info['eligible'] and min(np.linalg.norm(x-p) for p in positions) >= .05:
                positions.append(x)
                selected.append(int(i))
            details.append(dict(track=int(i),xyz=x.tolist(),selected=int(i) in selected,**info))
        record = {k:row[k] for k in ('unit','section','group')}
        manifest.append(dict(**record,anchors=seeds,details=details,connected=bool(patch.connected),
            path_m=patch.separation if np.isfinite(patch.separation) else None, selected=selected))
        requests.append(dict(**record,offset_cm=row['prior_cm'],track_ids=' '.join(map(str,selected))))
        print(row['section'], row['group'], 'nearby',len(nearby),'selected',len(selected))
    out.mkdir(parents=True)
    shutil.copyfile(search/'cameras.npz',out/'cameras.npz')
    write(out/'search.json',dict(names=old['names'],photos=old['photos'],groups=requests,results=[]))
    write(out/'plan.json',dict(radius=radius,groups=manifest))
    write(out/'receipt.json',dict(source=sr['source'],matches=sr['matches'],probe=sr['probe'],
        parent=vr['search'],verified=sha(verified/'receipt.json'),working=sha(working/'surface.json'),
        code=sha(Path(__file__)),outputs={n:sha(out/n) for n in ('search.json','cameras.npz','plan.json')}))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('working','matches','probe','search','verified','out'):
        p.add_argument(name,type=Path)
    p.add_argument('--radius',type=float,default=.8)
    from .storage import parse_paths
    run(**vars(parse_paths(p)))

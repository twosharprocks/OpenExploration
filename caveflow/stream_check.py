"""Check optical links between camera streams on a fixed COLMAP anchor."""
import argparse
from collections import defaultdict
from itertools import combinations
from pathlib import Path

import numpy as np

from .recovery_mesh import read, sha, write
from .refine_evidence import require
from .section_check import intersect


def link(values):
    """Use the same metric requirements as a section join."""
    z = np.asarray(values, dtype=float)
    require(z.ndim == 2 and z.shape[1] == 4 and len(z) and np.isfinite(z).all()
            and (z[:,3] >= 0).all(), 'Invalid shared observations')
    d = z[:,3]
    cells = len(np.unique(np.floor(z[d<=.1,:3]/.25),axis=0))
    passed = len(z)>=12 and cells>=4 and np.median(d)<=.10 and np.mean(d<=.25)>=.7
    return dict(tracks=len(z), cells=cells, median_m=float(np.median(d)),
                p90_m=float(np.percentile(d,90)), within25=int(sum(d<=.25)), passed=bool(passed))


def reachable(anchor, links):
    reached = {anchor}
    while True:
        more = {x for pair in links if reached.intersection(pair) for x in pair}
        if more <= reached:
            return sorted(reached)
        reached.update(more)


def run(anchor, mapped, streams, scale, out):
    import pycolmap
    require(0<scale<1e7 and not out.exists(), 'Check metric scale and output path')
    sets = read(streams)
    owners = {n:k for k,group in sets.items() for n in group}
    require(len(owners)==sum(map(len,sets.values())) and len(sets)>1, 'Overlapping or missing streams')
    old = pycolmap.Reconstruction(anchor)
    rec = pycolmap.Reconstruction(mapped)
    names = {rec.images[k].name for k in rec.reg_image_ids()}
    base = {old.images[k].name for k in old.reg_image_ids()}
    require(base and base<=names<=owners.keys(), 'Missing anchor or unlisted views')
    labels = {owners[n] for n in base}
    require(len(labels)==1, 'Choose a single anchor stream')
    for n in base:
        a,b = old.find_image_with_name(n),rec.find_image_with_name(n)
        require(a.camera.model==b.camera.model and np.allclose(a.camera.params,b.camera.params,atol=1e-9,rtol=0)
                and np.allclose(a.cam_from_world().matrix(),b.cam_from_world().matrix(),atol=1e-9,rtol=0),
                'Moved anchor or changed intrinsics')
    views = {}
    for k in rec.reg_image_ids():
        im = rec.images[k]
        views[k] = (owners[im.name],im.projection_center(),im.cam_from_world().rotation.matrix().T,im)
    hits = defaultdict(list)
    for pid,p in rec.points3D.items():
        by = defaultdict(list)
        for e in p.track.elements:
            by[views[e.image_id][0]].append(e)
        if sum(len(obs)>=2 for obs in by.values())<2:
            continue
        xyz = {}
        for camera,obs in by.items():
            if len(obs)<2:
                continue
            centres, rays = [], []
            for e in obs:
                _,centre,R,im = views[e.image_id]
                q = im.camera.cam_from_img(im.point2D(e.point2D_idx).xy)
                if q is not None and np.isfinite(q).all():
                    centres.append(centre)
                    rays.append(R@np.r_[q,1.])
            point = intersect(centres,rays)
            if point is not None:
                xyz[camera] = scale*point
        for a,b in combinations(sorted(xyz),2):
            hits[a,b].append((pid,*((xyz[a]+xyz[b])/2),np.linalg.norm(xyz[a]-xyz[b])))
    edges,links = [],[]
    out.mkdir(parents=True)
    for (a,b),values in sorted(hits.items()):
        result = link([row[1:] for row in values])
        filename = f'pair{len(edges)}.npz'
        np.savez_compressed(out/filename,track=np.array([row[0] for row in values],dtype=np.uint64),
                            midpoint_and_distance=np.array([row[1:] for row in values]))
        edges.append(dict(a=a,b=b,file=filename,sha=sha(out/filename),**result))
        if result['passed']:
            links.append((a,b))
    fixed = next(iter(labels))
    report = dict(scale=scale,anchor=fixed,reachable=reachable(fixed,links),edges=edges,
                  registered={k:sorted(names.intersection(v)) for k,v in sets.items()},
                  missing={k:sorted(set(v)-names) for k,v in sets.items()},
                  streams=sha(streams),code=sha(Path(__file__)),
                  inputs={k:{f.name:sha(f) for f in d.glob('*.bin')} for k,d in
                          [('fixed',anchor),('mapped',mapped)]})
    write(out/'check.json',report)
    print('Verified paths from',fixed,'to',report['reachable'])
    for e in edges:
        print(e['a'],e['b'],e['tracks'],e['cells'],round(e['median_m'],4),e['passed'])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('anchor','mapped','streams','out'):
        parser.add_argument(key,type=Path)
    parser.add_argument('--scale',type=float,required=True)
    from .storage import parse_paths
    args=parse_paths(parser)
    run(args.anchor,args.mapped,args.streams,args.scale,args.out)

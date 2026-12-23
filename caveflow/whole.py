"""Merge validated COLMAP sections in one fixed frame and screen a review surface."""
from pathlib import Path
import argparse
import json
import shutil
import numpy as np
from .__main__ import sha, write
from .depth_bank import command
from .sections import load_plan
from .section_check import connected
from .surface_guard import measure, screen, save_mesh
from .model import read_ply,glb

DT=np.dtype([('xyz','<f4',3),('normal','<f4',3),('rgb','u1',3)])
HEADER="""ply
format binary_little_endian 1.0
element vertex {}
property float x
property float y
property float z
property float nx
property float ny
property float nz
property uchar red
property uchar green
property uchar blue
end_header
"""


def oriented(path):
    with path.open('rb') as f:
        rows=[f.readline(256).strip().decode('ascii') for _ in HEADER.splitlines()]
        n=int(rows[2].split()[-1])
        if rows!=HEADER.format(n).splitlines() or not 0<n<=50000000 or path.stat().st_size-f.tell()!=n*DT.itemsize:
            raise ValueError('Expected a complete oriented COLMAP cloud')
        a=np.fromfile(f,DT,n)
    if not np.isfinite(a['xyz']).all() or not np.isfinite(a['normal']).all():
        raise ValueError('Invalid dense sample')
    return a


def voxel(a,step):
    """Keep one actual observation nearest the cell centre. Never average walls."""
    if not 0<step<=1 or not len(a):
        raise ValueError('Check voxel size and input')
    x=a['xyz'].astype(float)/step
    if not np.isfinite(x).all() or np.max(abs(x))>=2**20:
        raise ValueError('Use a local metric frame')
    h=np.floor(x).astype(np.int64)
    u,v,w=(h+2**20).T
    keys=(u<<42)+(v<<21)+w
    ix=np.lexsort((np.sum((x-h-.5)**2,axis=1),keys))
    return a[ix[np.r_[True,np.diff(keys[ix])!=0]]]


def combine(bank,plan,checks,tiles,transform,out,step,workers=4):
    from scipy.spatial import cKDTree
    groups=load_plan(plan,bank)
    report=json.loads(checks.read_bytes())
    s=float(transform['scale'])
    r=np.array(transform['rotation'],float)
    off=np.array(transform['offset'],float)
    if (not 0<s<1e7 or not np.isclose(s,report['scale'],atol=0,rtol=1e-9) or
            r.shape!=(3,3) or not np.allclose(r.T@r,np.eye(3),atol=1e-7) or
            not np.isclose(np.linalg.det(r),1) or off.shape!=(3,) or not np.isfinite(off).all()):
        raise ValueError('Expected the checked scale, a proper rotation and a finite offset')
    ph=sha(plan/'sections.json')
    bh=sha(bank/'bank.json')
    if not report['connected'] or report['plan']!=ph:
        raise ValueError('Disconnected or changed section plan')
    out.mkdir(parents=True)
    clouds={}
    records={}
    for g in groups:
        k=g['id']
        if not k.isalnum() or k in clouds:
            raise ValueError('Invalid section id')
        path=tiles/k
        meta=json.loads((path/'run.json').read_bytes())
        source=path/'fused.ply'
        if (meta['plan']!=ph or meta['bank']!=bh or meta['cloud']!=sha(source)
                or meta['views']!=sorted(g['core']+([] if meta['core_only'] else g['overlap']))):
            raise ValueError('Stale tile '+k)
        a=oriented(source)
        n=len(a)
        a=a[np.linalg.norm(a['normal'],axis=1)>.5]
        a['xyz']=(a['xyz']@r)*s+off
        a['normal']=a['normal']@r
        clouds[k]=voxel(a,step)
        records[k]=dict(run=sha(path/'run.json'),original=n,cells=len(clouds[k]))
    trees={k:cKDTree(v['xyz']) for k,v in clouds.items()}
    links=[]
    stats=[]
    for pair in report['edges']:
        if not pair['passed']:
            continue
        a,b=pair['a'],pair['b']
        support=[]
        for u,v in [(a,b),(b,a)]:
            x=clouds[u]['xyz']
            dist=trees[v].query(x,distance_upper_bound=.20,workers=workers)[0]
            # Conditional on local proximity. The nonoverlapping parts are expected.
            near=int(np.sum(dist<.20))
            close=int(np.sum(dist<.06))
            support.append(dict(near=near,close=close,ratio=close/max(1,near)))
        good=all(q['close']>=100 and q['ratio']>=.35 for q in support)
        if good:
            links.append((a,b))
        stats.append(dict(a=a,b=b,passed=good,support=support))
    ok=connected(clouds,links)
    write(out/'overlap.json',dict(connected=ok,edges=stats,tiles=records,plan=ph,checks=sha(checks),bank=bh))
    if not ok:
        raise ValueError('Dense overlaps disconnected. Inspect overlap.json')
    del trees
    x=voxel(np.concatenate(list(clouds.values())),step)
    # Remove isolated samples without moving any retained sample.
    good=cKDTree(x['xyz']).query(x['xyz'],k=[5],workers=workers)[0][:,0]<=step*2.5
    with (out/'merged.ply').open('xb') as f:
        f.write(HEADER.format(int(good.sum())).encode())
        x[good].tofile(f)
    write(out/'merge.json',dict(transform=transform,voxel=step,count=int(good.sum()),isolated=int((~good).sum()),
        cloud=sha(out/'merged.ply'),overlap=sha(out/'overlap.json'),code=sha(Path(__file__))))
    print(len(links),'dense links.',int(good.sum()),'merged points',flush=True)


def surface(src,out,colmap,reserve,depth,trim,tol,edge,workers):
    p=src/'merged.ply'
    meta=json.loads((src/'merge.json').read_bytes())
    if sha(p)!=meta['cloud'] or not 7<=depth<=12 or not 0<trim<=15 or not 0<tol<edge<=1:
        raise ValueError('Invalid source or meshing parameters')
    out.mkdir(parents=True)
    mesh=out/'candidate.ply'
    command(colmap,out/'poisson.log',reserve,'poisson_mesher',input_path=p,output_path=mesh,
            **{'PoissonMeshing.depth':depth,'PoissonMeshing.trim':trim,'PoissonMeshing.num_threads':workers})
    with mesh.open('rb') as stream:
        header=stream.read(4096).split(b'end_header',1)[0].splitlines()
    if b'element vertex 0' in header or b'element face 0' in header:
        raise ValueError('Empty Poisson surface. Preserve the merged cloud. Inspect its density '
                         'and try caveflow.whole mesh with a lower --trim in a fresh directory. '
                         'Keep the support and edge limits and validate the resulting triangles.')
    v,c,f=read_ply(mesh,max_vertices=6_000_000,max_faces=12_000_000)
    cloud=oriented(p)['xyz']
    worst,length,area=measure(v,f,cloud,1,workers)
    keep=screen(worst,length,area,tol,edge)
    np.save(out/'keep.npy',keep)
    save_mesh(out/'supported.ply',v,c,f[keep])
    xyz,rgb,faces=read_ply(out/'supported.ply',max_vertices=6_000_000,max_faces=12_000_000)
    glb(out/'surface.glb',xyz,rgb,faces,4)
    write(out/'surface.json',dict(source=sha(src/'merge.json'),faces=len(faces),vertices=len(xyz),
          candidate=len(f),area_m2=float(area[keep].sum()),rejected_m2=float(area[~keep].sum()),
          max_edge=edge,tolerance=tol,code=sha(Path(__file__)),outputs={q.name:sha(q) for q in out.iterdir() if q.is_file()}))
    print(len(faces),'supported faces of',len(f),flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(required=True,dest='op')
    m=sub.add_parser('merge')
    for k in ('bank','plan','check','tiles','transform'):
        m.add_argument(k,type=Path)
    m.add_argument('--voxel',type=float,default=.035)
    g=sub.add_parser('mesh')
    g.add_argument('source',type=Path)
    g.add_argument('--colmap',default='colmap')
    g.add_argument('--depth',type=int,default=10)
    g.add_argument('--trim',type=float,default=7)
    g.add_argument('--support',type=float,default=.06)
    g.add_argument('--edge',type=float,default=.15)
    for q in (m,g):
        q.add_argument('out',type=Path)
        q.add_argument('--workers',type=int,default=4)
        q.add_argument('--reserve-gib',type=float,required=True)
    from .storage import parse_paths
    a=parse_paths(p, raw="transform")
    dest=a.out.resolve()
    if (dest.exists() or not 1<=a.workers<=16 or not 0<=a.reserve_gib<100000
            or shutil.disk_usage(next(v for v in dest.parents if v.exists())).free<(a.reserve_gib+5)*2**30):
        p.error('Use a fresh output, 1 to 16 workers and reserve plus 5 GiB scratch')
    if a.op=='merge':
        t=json.loads(a.transform.read_bytes())
        combine(a.bank,a.plan,a.check,a.tiles,{k:t[k] for k in ('scale','rotation','offset')},dest,a.voxel,a.workers)
    else:
        surface(a.source,dest,a.colmap,a.reserve_gib,a.depth,a.trim,a.support,a.edge,a.workers)


if __name__=='__main__':
    main()

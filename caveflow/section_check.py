"""Check section joins with disjoint sets of rays, without re-registering the sections."""
from pathlib import Path
import argparse
from itertools import combinations
from collections import defaultdict
import numpy as np
from .sections import load_plan
from .__main__ import sha,write


def intersect(origins,directions):
    if len(origins)<2:
        return None
    c=np.array(origins)
    d=np.array(directions)
    d/=np.linalg.norm(d,axis=1)[:,None]
    if (d@d.T).min()>np.cos(np.deg2rad(3)):
        return None
    p=np.eye(3)-d[:,:,None]*d[:,None,:]
    if np.linalg.cond(p.sum(0))>1e5:
        return None
    x=np.linalg.solve(p.sum(0),np.einsum('ijk,ik->j',p,c))
    delta=x-c
    if np.any(np.sum(delta*d,1)<=np.cos(np.deg2rad(.5))*np.linalg.norm(delta,axis=1)):
        return None
    return x


def connected(keys,links):
    seen={min(keys)}
    for _ in keys:
        for a,b in links:
            if a in seen or b in seen:
                seen.update([a,b])
    return seen==set(keys)


def check(bank,plan,scale,out):
    import pycolmap
    if not 0<scale<1e7 or out.exists():
        raise ValueError('Specify metric scale and a fresh file')
    groups=load_plan(plan,bank)
    owners={k:g['id'] for g in groups for k in g['core']}
    model=pycolmap.Reconstruction(bank/'sparse')
    cam={}
    for i in model.reg_image_ids():
        im=model.images[i]
        proj=im.cam_from_world().rotation.matrix().T@np.linalg.inv(im.camera.calibration_matrix())
        cam[i]=owners[im.name],im.projection_center(),proj,im
    hits=defaultdict(list)
    for pid,pt in model.points3D.items():
        rays=defaultdict(list)
        for e in pt.track.elements:
            k,c,p,im=cam[e.image_id]
            u,v=im.point2D(e.point2D_idx).xy
            rays[k].append((c,p@[u,v,1.]))
        if len(rays)<2:
            continue
        points={k:intersect(*zip(*r)) for k,r in rays.items() if len(r)>=2}
        for a,b in combinations(sorted(k for k,v in points.items() if v is not None),2):
            hits[a,b].append((pid,*((points[a]+points[b])*scale/2),np.linalg.norm(points[a]-points[b])*scale))
    edges=[]
    matches=[]
    for (a,b),values in sorted(hits.items()):
        z=np.asarray(values)
        err=z[:,-1]
        cells=len(np.unique(np.floor(z[err<=.1,1:4]*4),axis=0))
        ok=bool(len(z)>=12 and cells>=4 and np.median(err)<=.10 and np.mean(err<=.25)>=.7)
        edges.append(dict(a=a,b=b,n=len(z),median=float(np.median(err)),p90=float(np.percentile(err,90)),
                          within25=float(np.mean(err<=.25)),cells=cells,passed=ok))
        if ok:
            matches.append((a,b))
    keys=[g['id'] for g in groups]
    write(out,dict(scale=scale,plan=sha(plan/'sections.json'),connected=connected(keys,matches),
                   edges=edges,code=sha(Path(__file__))))
    print(len(matches),'validated edges. Connected:',connected(keys,matches))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('bank','plan','out'):
        p.add_argument(k,type=Path)
    p.add_argument('--scale',type=float,required=True)
    from .storage import parse_paths
    a=parse_paths(p)
    check(a.bank,a.plan,a.scale,a.out)

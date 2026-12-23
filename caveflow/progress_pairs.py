"""Choose overlapping frusta and triangulate matching rock observations from image pixels."""
import numpy as np
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from .progress_features import rotation
from .recovery_mesh import read,sha,write
from .refine_evidence import require


def nominate(centres,rotations,cameras,steps,width=7):
    from scipy.spatial import cKDTree
    tree=cKDTree(centres)
    axis=rotations[:,:,2]
    look=centres+1.5*axis
    pairs=set()
    for k,x in enumerate(centres):
        ids=np.asarray(tree.query_ball_point(x,3.2))
        dist=np.linalg.norm(x-centres[ids],axis=1)
        dot=axis[ids]@axis[k]
        gap=np.linalg.norm(look[ids]-look[k],axis=1)
        ok=(dist>.085)&(dot>.18)&(gap<2.45)
        score=gap+.36*np.abs(dist-.42)-.25*dot
        ordered=ids[np.argsort(np.where(ok,score,np.inf),kind='stable')[:sum(ok)]]
        choices=[]
        for mask in ((steps<steps[k])&(cameras==cameras[k]),(steps>steps[k])&(cameras==cameras[k]),
                     cameras!=cameras[k],np.abs(steps-steps[k])>60):
            subset=ordered[mask[ordered]]
            if len(subset) and subset[0] not in choices:choices.append(subset[0])
        for m in ordered:
            if m not in choices:choices.append(m)
            if len(choices)>=width:break
        for m in choices:
            pairs.add(tuple(sorted((int(k),int(m)))))
    return sorted(pairs)


def directions(pixels,R):
    x=np.column_stack(((pixels-[348.,304.5])/410.,np.ones(len(pixels))))@R.T
    return x/np.linalg.norm(x,axis=1)[:,None]


def cross(x,a,y,b):
    # Closest points on unit rays. Large depth uncertainty at small intersection angles is excluded.
    dot=(a*b).sum(1)
    den=np.maximum(1-dot**2,1e-10)
    u=a@(y-x)
    v=b@(y-x)
    s=(u-dot*v)/den
    t=(dot*u-v)/den
    p=x+a*s[:,None]
    q=y+b*t[:,None]
    d=np.linalg.norm(p-q,axis=1)
    valid=(dot<np.cos(np.deg2rad(3)))&(dot>-.3)&(s>.16)&(t>.16)&(s<6)&(t<6)
    valid&=(d<.035)&(d<.009*np.minimum(s,t))
    return (p+q)/2,valid


def run(root,manifest='views.json',start=0,folder='matches',candidates=None):
    import cv2, time,shutil
    cv2.setNumThreads(1)
    data=read(root/manifest)['images']
    names=list(data)
    X=np.array([r['center'] for r in data.values()])
    R=np.stack([rotation(r) for r in data.values()])
    cam=np.array([r['cam'] for r in data.values()])
    steps=np.array([r['time'] for r in data.values()])
    path=root/folder
    path.mkdir(exist_ok=True)
    pairs=nominate(X,R,cam,steps) if candidates is None else sorted(set(candidates))
    if candidates is not None:
        require(not start and not any(path.glob('*.npz')) and not (path/'done.json').exists(),'Use a fresh target')
        require(all(0<=a<b<len(names) for a,b in pairs),'Invalid candidate indices')
    if start:
        pairs={pair for pair in pairs if pair[1]>=start}
        for stream in np.unique(cam[start:]):
            seq=np.flatnonzero(cam==stream)
            seq=seq[np.argsort(steps[seq])]
            for idx,a in enumerate(seq):
                for b in seq[idx+1:idx+4]:
                    if max(a,b)>=start and steps[b]-steps[a]<=8 and np.linalg.norm(X[a]-X[b])>.08:
                        pairs.add(tuple(sorted((int(a),int(b)))))
        pairs=sorted(pairs)
    # Process both sides of an overlap only once when the later block arrives.
    jobs={}
    for a,b in pairs:jobs.setdefault(b//100,[]).append((a,b))
    print(len(pairs),'pairs',flush=True)
    @lru_cache(320)
    def features(k):
        with np.load(root/'features'/(names[k]+'.npz')) as f:
            xy,des=f['xy'],f['des'].astype('f')
        return directions(xy,R[k]),np.sqrt(des/np.maximum(1,des.sum(1,keepdims=True)))
    def match(ab):
        a,b=ab
        x,p=features(a);y,q=features(b)
        if min(len(p),len(q))<12:return None
        ok=np.array([(m.queryIdx,m.trainIdx) for m,n in cv2.BFMatcher().knnMatch(p,q,k=2)
                     if m.distance<.79*n.distance],dtype=np.int32)
        if len(ok)<8:return None
        _,indices,counts=np.unique(ok[:,1],return_inverse=True,return_counts=True)
        ix,iy=ok[counts[indices.ravel()]==1].T
        xyz,keep=cross(X[a],x[ix],X[b],y[iy])
        if keep.sum()<8:return None
        rows=np.column_stack([np.full(keep.sum(),a),ix[keep],np.full(keep.sum(),b),iy[keep]]).astype('i4')
        return rows,xyz[keep].astype('f')
    stamps={}
    with ThreadPoolExecutor(7) as pool:
        for k,task in sorted(jobs.items()):
            block=path/f'{k:03d}.npz'
            if not block.exists():
                for _ in range(600):
                    if all((root/'features'/(names[n]+'.npz')).exists() for n in set(b for _,b in task)):break
                    time.sleep(1)
                require(shutil.disk_usage(root).free>52*2**30,'Insufficient reserve')
                found=[r for r in pool.map(match,task) if r is not None]
                rows=np.concatenate([x for x,y in found]) if found else np.empty((0,4),'i4')
                xyz=np.concatenate([y for x,y in found]) if found else np.empty((0,3),'f')
                with block.open('xb') as f:np.savez(f,ids=rows,xyz=xyz)
                print(k,len(task),len(found),len(rows),flush=True)
            stamps[block.name]=sha(block)
    write(path/'done.json',dict(pairs=len(pairs),views=sha(root/manifest),files=stamps,code=sha(Path(__file__))))

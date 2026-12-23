"""Check repeat-visit rock coordinates without fitting poses to the test cell."""
import numpy as np
from itertools import combinations
from .revisit import check_pose
from .refine_evidence import require

def intersect(x,y,a,b):
    """Midpoint of two forward rays with adequate parallax, in local metres."""
    dot=float(a@b)
    if not (-.3<dot<np.cos(np.deg2rad(3))):return None
    u=a@(y-x)
    v=b@(y-x)
    l=(u-dot*v)/(1-dot**2)
    h=(dot*u-v)/(1-dot**2)
    if min(l,h)<.16 or max(l,h)>6:return None
    p=x+l*a
    q=y+h*b
    if np.linalg.norm(p-q)>min(.035,.012*min(l,h)):return None
    return (p+q)*.5

def check_cells(xyz,views,params,cell=.25):
    """views maps each photo to (reference index array, measured pixels)."""
    import cv2
    xyz=np.asarray(xyz,float)
    require(np.isfinite(cell) and cell>0 and xyz.ndim==2 and xyz.shape[1]==3 and np.isfinite(xyz).all(),'Invalid coordinates')
    _,lab=np.unique(np.floor(xyz/cell),axis=0,return_inverse=True)
    lab=lab.ravel()
    obs=[[] for _ in xyz]
    for name,(idx,uv) in views.items():
        idx=np.asarray(idx)
        require(idx.ndim==1 and (idx.size==0 or idx.dtype.kind in 'iu') and name in params,'Invalid track indices or missing camera')
        require(np.asarray(uv).shape==(len(idx),2) and np.isfinite(uv).all(),'Invalid measured pixels')
        require(len(idx)==len(set(idx)) and len(idx)==len(uv) and np.all((idx>=0)&(idx<len(xyz))),'Nonunique or invalid track')
        for k,pix in zip(idx,uv):obs[k].append((name,pix))
    records=[]
    for group in np.unique(lab):
        tests=[k for k in np.flatnonzero(lab==group) if len(obs[k])>=2]
        if not tests:continue
        poses={}
        for name,(idx,uv) in sorted(views.items()):
            idx=np.asarray(idx,int)
            train=lab[idx]!=group
            if not np.any(~train) or train.sum()<12:continue
            pose=check_pose(xyz[idx[train]],np.asarray(uv)[train],params[name])
            if pose['candidate']:poses[name]=(np.array(pose['center']),np.array(pose['rotation']))
        for k in tests:
            rays={}
            for name,pix in obs[k]:
                if name not in poses:continue
                fx,fy,cx,cy,*dist=params[name]
                K=np.array([[fx,0,cx],[0,fy,cy],[0,0,1.]],float)
                p=cv2.undistortPoints(np.array(pix,float).reshape(1,1,2),K,np.array(dist,float)).ravel()
                center,rot=poses[name]
                direction=rot@np.r_[p,1.]
                rays[name]=(center,direction/np.linalg.norm(direction))
            pts=[]
            for i,j in combinations(sorted(rays),2):
                p=intersect(rays[i][0],rays[j][0],rays[i][1],rays[j][1])
                if p is not None:pts.append(p)
            error=float(np.linalg.norm(np.median(pts,axis=0)-xyz[k])) if pts else None
            records.append(dict(cell=int(group),index=int(k),poses=sorted(rays),pairs=len(pts),error_m=error))
    return records

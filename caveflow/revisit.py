"""Screen a separate pass against fixed rock tracks. Do not import query poses."""
import numpy as np
from .refine_evidence import require

def root(descriptors):
    d=np.asarray(descriptors,dtype=np.float32)
    require(d.ndim==2 and np.isfinite(d).all() and (d>=0).all(), 'Expected nonnegative descriptors')
    scale=d.sum(1,keepdims=True)
    return np.sqrt(d/np.where(scale>0,scale,1))

def unique_matches(indices,distances,ratio=.86):
    """Retain one query per distinct reference track. FLANN uses squared distances."""
    require(0<ratio<1 and indices.shape==distances.shape and indices.ndim==2 and indices.shape[1]==2,'Check matches')
    valid=(indices>=0).all(1)&np.isfinite(distances).all(1)&(distances>=0).all(1)
    ok=np.flatnonzero(valid&(indices[:,0]!=indices[:,1])&(distances[:,0]<ratio**2*distances[:,1]))
    rank=ok[np.argsort(distances[ok,0]/distances[ok,1],kind='stable')]
    _,keep=np.unique(indices[rank,0],return_index=True)
    return rank[keep],indices[rank[keep],0]

def check_pose(xyz,uv,params,limit=4.,minimum=12):
    """Estimate from one image only and report spatial spread. Still requires repeat confirmation."""
    import cv2
    require(len(uv)==len(xyz) and len(params)==12 and minimum>=8 and limit>0,'Check camera or observations')
    rec=dict(matches=len(xyz),inliers=0,cells=0,tiles=0,candidate=False)
    if len(xyz)<minimum:return rec
    xyz=np.ascontiguousarray(xyz,float)
    uv=np.ascontiguousarray(uv,float)
    fx,fy,cx,cy,*dist=params
    require(xyz.shape==(len(uv),3) and uv.shape==(len(xyz),2)
            and np.isfinite(xyz).all() and np.isfinite(uv).all()
            and np.isfinite(params).all() and min(fx,fy)>0, 'Invalid pinhole observations')
    K=np.array([[fx,0,cx],[0,fy,cy],[0,0,1.]],float)
    dist=np.array(dist,float)
    ok,r,t,ids=cv2.solvePnPRansac(xyz,uv,K,dist,iterationsCount=2500,
        reprojectionError=limit,confidence=.999,flags=cv2.SOLVEPNP_AP3P)
    if not ok or ids is None:return rec
    R=cv2.Rodrigues(r)[0]
    err=np.linalg.norm(cv2.projectPoints(xyz,r,t,K,dist)[0].reshape(-1,2)-uv,axis=1)
    keep=np.flatnonzero((err<=limit)&((xyz@R.T+t.reshape(3))[:,2]>.1))
    cells=len(np.unique(np.floor(xyz[keep]/.25),axis=0))
    tiles=len(np.unique(np.floor(uv[keep]/[fx*.2,fy*.2]),axis=0))
    rec.update(inliers=len(keep),cells=cells,tiles=tiles,candidate=bool(len(keep)>=minimum and cells>=4 and tiles>=4))
    if rec['candidate']:
        rec.update(center=(-R.T@t.ravel()).tolist(),rotation=R.T.tolist(),mask=keep.tolist(),median=float(np.median(err[keep])))
    return rec

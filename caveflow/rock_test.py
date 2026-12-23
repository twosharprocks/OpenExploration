"""Test a rigid transform on separate returns, including spatial support and sensitivity."""
import numpy as np
from .registration import planes,voxel,fit,logrot,thin


def verify(x,y,r,c):
    """Inputs must already be separated from the pose estimation and proposal returns."""
    a=planes(x,.055)
    b=planes(y,.055)
    def check(a,b,r,c):
        p,t,n,w=a
        q,_,m,v=b
        dst=q@r.T+c
        d,k=t.query(dst,distance_upper_bound=.16)
        k=np.minimum(k,len(p)-1)
        aligned=np.abs(np.einsum('ij,ij->i',n[k],m@r.T))
        plane=np.abs(np.einsum('ij,ij->i',dst-p[k],n[k]))
        ok=(d<.085)&(aligned>.91)&(plane<.035)&(w[k]>.08)&(v>.08)
        index=np.floor(q/.6).astype(np.int64)
        bins=(index[:,0]<<42)+(index[:,1]<<21)+index[:,2]
        _,ids,total=np.unique(bins,return_inverse=True,return_counts=True)
        good=np.bincount(ids,weights=ok,minlength=len(total))
        strong=(good>=12)&(good>=.38*total)
        region=strong[ids]
        return dict(strong=int(strong.sum()),hits=int(ok.sum()),total=len(q),
                    med=float(np.median(d[region])) if region.any() else None,
                    p90=float(np.percentile(np.minimum(d[region],.5),90)) if region.any() else None)
    s1=check(a,b,r,c)
    s2=check(b,a,r.T,-r.T@c)
    rr,cc,cond=fit(thin(b[0],30000),a,r,c,.12,12)
    common=b[0][a[1].query(b[0]@r.T+c,distance_upper_bound=.08)[0]<.08]
    shift=np.linalg.norm(common@(rr-r).T+cc-c,axis=1)
    return dict(moving=s1,fixed=s2,check_change_m=float(np.median(shift)) if len(shift) else None,
                check_angle_deg=float(np.rad2deg(np.linalg.norm(logrot(rr@r.T)))),conditioning=cond)

"""Experimental multi-session fit. Use only reviewed rock ties and preserve raw tracks."""
import numpy as np
from scipy.spatial.transform import Rotation
from scipy.optimize import least_squares
from .odometry import rotation, logrot


def matrices(values,indices,fractions):
    v=values[indices]
    r=rotation(v[:,:3])@rotation(np.column_stack((fractions*0,fractions*0,fractions*v[:,6])))
    return r,v[:,3:6]+fractions[:,None]*v[:,7:10]


def apply(values,index,xyz,fractions):
    v=values[index]
    angle=fractions*v[6]
    x,y,z=xyz.T
    c,s=np.cos(angle),np.sin(angle)
    local=np.column_stack((c*x-s*y,s*x+c*y,z))
    return local@rotation(v[:3]).T+v[3:6]+fractions[:,None]*v[7:10]


def solve(n,edges,scales,root=0):
    """Fit a rigid pose per session plus a smooth yaw/XYZ change over each return loop.

    Each tie records a transform from B to A, B's local pivot and the correction
    fractions at the two observation times. Scales set drift regularisation only.
    """
    v=np.zeros((n,10))
    ia,ib,fa,fb,rr,cc,pivot=[np.array(z) for z in zip(*edges)]
    seen={root}
    while len(seen)<n:
        old=len(seen)
        for i,j,_,_,r,c,_ in edges:
            if i in seen and j not in seen:
                base=rotation(v[i,:3])
                v[j,:3]=logrot(base@r)
                v[j,3:6]=v[i,3:6]+base@c
                seen.add(j)
            if j in seen and i not in seen:
                base=rotation(v[j,:3])@r.T
                v[i,:3]=logrot(base)
                v[i,3:6]=v[j,3:6]-base@c
                seen.add(i)
        if len(seen)==old:
            raise ValueError("Disconnected observations, solve components separately")
    free=np.ones(v.shape,dtype=bool)
    free[root,:6]=False
    disp=np.einsum('ijk,ik->ij',rr,pivot)+cc
    def errors(u):
        w=v.copy()
        w[free]=u
        a,x=matrices(w,ia,fa)
        b,y=matrices(w,ib,fb)
        lin=x-y+np.einsum('ijk,ik->ij',a,disp)-np.einsum('ijk,ik->ij',b,pivot)
        ang=logrot(a@rr@b.transpose(0,2,1))
        return w,lin,ang
    def residual(u):
        w,lin,ang=errors(u)
        tilt=rotation(w[:,:3])[:,:2,2]
        return np.r_[lin.ravel()/.04,ang.ravel()/np.deg2rad(.5),
                     (w[:,6:]/scales).ravel(),tilt.ravel()/.015]
    out=least_squares(residual,v[free],loss='soft_l1',max_nfev=120)
    if not out.success:raise ValueError(out.message)
    w,lin,ang=errors(out.x)
    return w,np.linalg.norm(lin,axis=1),np.rad2deg(np.linalg.norm(ang,axis=1))

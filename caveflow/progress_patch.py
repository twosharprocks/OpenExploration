"""Triangulate only local photo patches with three-view depth. Never triangulate between photos."""
import numpy as np
from .refine_evidence import require

def recheck(xyz,src,obs,X,R):
    """Intersect the two donor rays without using the centre ray and check its pixel."""
    def rays(k):
        u=(obs[:,2*k:2*k+2]-[348.,304.5])/410.
        a=np.einsum('nij,nj->ni',R[src[:,k]],np.column_stack((u,np.ones(len(u)))))
        return a/np.linalg.norm(a,axis=1)[:,None]
    a,b=rays(1),rays(2)
    x,y=X[src[:,1]],X[src[:,2]]
    dot=(a*b).sum(1)
    den=np.maximum(1-dot**2,1e-10)
    u=(a*(y-x)).sum(1)
    v=(b*(y-x)).sum(1)
    s=(u-dot*v)/den
    t=(dot*u-v)/den
    p=x+a*s[:,None]
    q=y+b*t[:,None]
    middle=(p+q)/2
    gap=np.linalg.norm(p-q,axis=1)
    local=np.einsum('nji,nj->ni',R[src[:,0]],middle-X[src[:,0]])
    pixel=410.*local[:,:2]/np.maximum(.01,local[:,2:])+[348.,304.5]
    err=np.linalg.norm(pixel-obs[:,:2],axis=1)
    delta=np.linalg.norm(middle-xyz,axis=1)
    valid=(dot<np.cos(np.deg2rad(3)))&(dot>-.3)&(s>.16)&(t>.16)&(s<6)&(t<6)
    valid&=(gap<.035)&(gap<.009*np.minimum(s,t))&(local[:,2]>.1)
    return valid&(err<=3)&(delta<.06),err

def triangles(xyz,src,obs,centres,max_pixels=17,max_edge=.13):
    from scipy.spatial import Delaunay
    order=np.argsort(src[:,0],kind='stable')
    result=[]
    for ix in np.split(order,np.flatnonzero(np.diff(src[order,0]))+1):
        if len(ix)<6:continue
        uv=obs[ix,:2]
        if np.linalg.matrix_rank(uv-uv.mean(0))<2:continue
        f=ix[Delaunay(uv).simplices]
        x=xyz[f]
        dp=np.linalg.norm(np.diff(obs[f[:,[0,1,2,0]],:2],axis=1),axis=2)
        lengths=np.linalg.norm(np.diff(x[:,[0,1,2,0]],axis=1),axis=2)
        n=np.cross(x[:,1]-x[:,0],x[:,2]-x[:,0])
        area=np.linalg.norm(n,axis=1)
        eye=centres[src[ix[0],0]]-x.mean(1)
        signed=(n*eye).sum(1)
        valid=(dp.max(1)<=max_pixels)&(lengths.max(1)<=max_edge)
        valid&=(area>.17*lengths.max(1)**2)&(abs(signed)>.22*area*np.linalg.norm(eye,axis=1))
        f[signed<0]=f[signed<0,::-1]
        if valid.sum()>=3:result.append(f[valid])
    return np.vstack(result) if result else np.empty((0,3),int)

def unique_samples(src,obs,delta):
    """Earlier samples win ties. One depth per pixel in each central view."""
    require(len(src)==len(obs)==len(delta),'Mismatched sample count')
    order=np.argsort(delta,kind='stable')
    _,idx=np.unique(np.column_stack([src[order,0],obs[order,:2]]),axis=0,return_index=True)
    return order[idx]

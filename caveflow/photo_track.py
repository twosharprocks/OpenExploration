"""Propose a correspondence from photographs and calibrated poses, never a 3D control."""
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Candidate:
    xy: tuple
    correlation: float
    roundtrip: float


def _curve(a,b,uv,stride):
    """Project the positive source ray through the target's distortion model.

    Sweep directions by angle rather than assuming a scale or a known depth.
    Carry a local fronto-parallel patch through the same mapping.
    """
    shift=b.rotation@(a.centre-b.centre)
    length=np.linalg.norm(shift)
    if length<=1e-12:
        raise ValueError("No camera translation")
    shift/=length
    rot=b.rotation@a.rotation.T
    ray=a.lens.ray(uv)
    d=rot@ray
    arc=np.arccos(np.clip(d@shift,-1.,1.))
    if abs(np.sin(arc))<1e-6:
        raise ValueError("View along the baseline")
    angles=np.linspace(0,arc,min(65536,int(arc*max(3000,max(b.lens.parts()[0])*2))+2))
    # The coefficients are proportional to the distance and baseline.
    depth=np.sin(arc-angles)
    q=depth[:,None]*d+np.sin(angles)[:,None]*shift
    front=q[:,2]>np.linalg.norm(q,axis=1)*.02
    depth,q=depth[front],q[front]
    xy=b.lens.pixel(q[:,:2]/q[:,2:])
    keep=((xy>=0)&(xy<b.lens.size)).all(axis=1)
    xy,depth,q=xy[keep],depth[keep],q[keep]
    if len(xy)<2:
        raise ValueError("No overlap here")
    # Resample at roughly one working pixel. Do not connect out-of-frame spans.
    distances=np.r_[0,np.cumsum(np.linalg.norm(np.diff(xy,axis=0),axis=1))]
    ids=np.unique(np.searchsorted(distances,np.linspace(0,distances[-1],
                  min(2304,2+int(distances[-1]/stride)))))
    xy,depth,q=xy[ids],depth[ids],q[ids]
    axes=[]
    for step in np.eye(2):
        v=a.lens.ray(uv+step)
        delta=rot@(v*(ray[2]/v[2])-ray)
        shifted=q+depth[:,None]*delta
        axes.append(b.lens.pixel(shifted[:,:2]/np.maximum(shifted[:,2:],1e-10))-xy)
    jac=np.stack(axes,axis=1)
    scales=np.linalg.svd(jac,compute_uv=False)
    valid=(scales[:,1]>.48)&(scales[:,0]<2.1)&(np.linalg.det(jac)>0)
    if not valid.any():
        raise ValueError("Too much viewpoint change")
    return xy[valid],jac[valid]


def _patches(img,xy):
    # Pixel centres at (i+.5, j+.5), matching the registration.
    h,w=img.shape
    x,y=(xy-.5).transpose(2,0,1)
    ok=((x>=0)&(y>=0)&(x<w-1)&(y<h-1)).all(1)
    x=x.clip(0,w-1.001)
    y=y.clip(0,h-1.001)
    i,j=x.astype(int),y.astype(int)
    u,v=x-i,y-j
    pixels=(1-v)*((1-u)*img[j,i]+u*img[j,i+1])+v*((1-u)*img[j+1,i]+u*img[j+1,i+1])
    pixels-=pixels.mean(1,keepdims=True)
    std=pixels.std(1)
    return pixels/np.maximum(std[:,None],1e-8),ok&(std>5.)


def _search(a,b,left,right,uv):
    stride=max(1.,max(a.lens.size)/1800)
    centre,jac=_curve(a,b,uv,stride)
    # Sample both fine texture and broader context. Avoid dependence on absolute lighting.
    t=np.r_[np.arange(-5,6)*1.5,[-16,-11,11,16]]*stride
    grid=np.stack(np.meshgrid(t,t),axis=-1).reshape(-1,2)
    seed,ok=_patches(left,(uv+grid)[None])
    if not ok[0]:
        raise ValueError("Flat patch or image edge")

    def scores(xy,mat):
        result=[]
        for i in range(0,len(xy),192):
            sl=slice(i,i+192)
            target,valid=_patches(right,xy[sl,None,:]+grid@mat[sl])
            result.append(np.where(valid,(seed*target).mean(1),-2.))
        return np.concatenate(result)

    initial=scores(centre,jac)
    # Refine several separated peaks in two dimensions, off the predicted curve.
    peaks=[]
    for _ in range(4):
        i=int(initial.argmax())
        if initial[i]<.25:
            break
        xy=centre[i].copy()
        initial[np.linalg.norm(centre-xy,axis=1)<9*stride]=-2
        for radius,step in ((2,1.),(2,.35),(1,.12)):
            v=np.arange(-radius,radius+1)*step*stride
            trials=xy+np.stack(np.meshgrid(v,v),axis=-1).reshape(-1,2)
            score=scores(trials,np.broadcast_to(jac[i],(len(trials),2,2)))
            best=int(score.argmax())
            xy=trials[best]
        peaks.append((float(score[best]),xy))
    peaks.sort(key=lambda p:p[0],reverse=True)
    if not peaks or peaks[0][0]<.76:
        raise ValueError("No clear texture match")
    score,xy=peaks[0]
    if len(peaks)>1 and score-peaks[1][0]<.065:
        raise ValueError("Several similar features")
    return xy,score


def suggest(source,target,source_image,target_image,uv):
    """Return a reversible proposal. Never use a fitted point or a stored track ID."""
    if source_image.size!=source.lens.size or target_image.size!=target.lens.size:
        raise ValueError("Photo size changed")
    left,right=(np.asarray(im.convert("L")) for im in (source_image,target_image))
    uv=np.asarray(uv,float)
    xy,score=_search(source,target,left,right,uv)
    back,reverse=_search(target,source,right,left,xy)
    err=float(np.linalg.norm(back-uv))
    if err>1.5:
        raise ValueError("Reverse match disagrees")
    return Candidate(tuple(map(float,xy)),min(score,reverse),err)

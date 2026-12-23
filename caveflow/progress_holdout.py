"""Validate a view against pairs of its locked neighbours. No camera updates."""
import numpy as np
from itertools import combinations
from .progress_pairs import cross,directions
from .progress_stereo import project

def check(chains,X,R,points):
    import cv2
    K=np.array([[410.,0,348.],[0,410.,304.5],[0,0,1.]])
    results={}
    for k,tracks in chains.items():
        q=[];uv=[]
        for ix,obs in tracks.items():
            votes=[]
            for a,b in combinations(obs,2):
                r=directions(points(a)[[obs[a]]],R[a])
                s=directions(points(b)[[obs[b]]],R[b])
                v,ok=cross(X[a],r,X[b],s)
                if ok[0]:votes.append(v[0])
            if not votes:continue
            loc=np.median(votes,axis=0)
            if np.linalg.norm(votes-loc,axis=1).max()>.05:continue
            q.append(loc);uv.append(points(k)[ix])
        if len(q)<12:continue
        q=np.array(q);uv=np.array(uv,dtype=float)
        if len(np.unique(np.floor(q/.25),axis=0))<4:continue
        pred,z=project(q,X[k],R[k])
        error=np.linalg.norm(pred-uv,axis=1)
        record=dict(tracks=len(q),median_px=float(np.median(error)),p90_px=float(np.quantile(error,.90)))
        results[int(k)]=record
        ok,rv,t,ids=cv2.solvePnPRansac(q,uv,K,None,iterationsCount=500,reprojectionError=3.,confidence=.999)
        if not ok or len(ids)<10:continue
        ids=ids.ravel()
        A=cv2.Rodrigues(rv)[0]
        c=-A.T@t.ravel()
        angle=np.arccos(np.clip((np.trace(A@R[k])-1)*.5,-1,1))
        record.update(inliers=len(ids),shift_m=float(np.linalg.norm(c-X[k])),angle_deg=float(np.rad2deg(angle)))
    return results

"""Gravity-guided 3D occupancy search, rigid refinement and separate return checks."""
import numpy as np
from scipy.fft import rfftn, irfftn
from scipy.spatial import cKDTree
from .odometry import voxel, planes, fit, rotation, logrot


def yaw(degrees):
    return rotation([0.,0.,np.deg2rad(degrees)])


def thin(x,n):
    return x if len(x)<=n else x[np.linspace(0,len(x)-1,n,dtype=int)]


def spectrum(x,shape,step):
    bins=np.floor(x/step+.5).astype(np.int32)
    g=np.zeros(shape,dtype=np.float32)
    g[tuple((bins%shape).T)]=1
    return rfftn(g)


def hypotheses(fixed,moving,step=.22,turn=5,limit=10,highpass=False):
    """Bounded circular correlation. Reject periodic aliases via direct 3D scoring."""
    origin=np.median(fixed,axis=0)
    centre=np.median(moving,axis=0)
    a=voxel(fixed-origin,step*.55)
    b=voxel(moving-centre,step*.55)
    shape=np.array([120,120,48])
    spec=spectrum(a,shape,step)
    if highpass:
        # Reduce the preference for similarly sized volumes with unrelated walls.
        k=[np.fft.fftfreq(s) for s in shape]
        power=k[0][:,None,None]**2+k[1][None,:,None]**2+k[2][None,None,:25]**2
        spec *= np.exp(-3*power)-np.exp(-45*power)
    peaks=[]
    for angle in range(0,360,turn):
        r=yaw(angle)
        y=b@r.T
        volume=irfftn(spec*spectrum(y,shape,step).conj())
        # Save more than one peak at each heading.
        for _ in range(2):
            idx=np.array(np.unravel_index(volume.argmax(),volume.shape))
            score=volume[tuple(idx)]
            shift=(idx+shape//2)%shape-shape//2
            peaks.append((float(score),angle,shift*step))
            volume[np.ix_(*[(i+np.arange(-2,3))%s for i,s in zip(idx,shape)])]=0
    selected=[]
    for count,angle,delta in sorted(peaks,key=lambda z:-z[0]):
        if any(abs((angle-v+180)%360-180)<=10 and np.linalg.norm(delta-u)<.6
               for _,v,u in selected):
            continue
        selected.append((count,angle,delta))
        if len(selected)>=limit:
            break
    return [(yaw(angle),origin+delta-yaw(angle)@centre) for _,angle,delta in selected]


def metrics(fixed,moving,r,c,radius=.08):
    """Score a transform on spatially thinned held-out returns from both scans."""
    y=moving@r.T+c
    d=cKDTree(fixed).query(y,distance_upper_bound=radius)[0]
    b=cKDTree(y).query(fixed,distance_upper_bound=radius)[0]
    hit=y[d<radius]
    if len(hit)<10:
        return dict(cells=0)
    vals=np.linalg.eigvalsh(np.cov(hit.T))
    return dict(cells=len(voxel(hit,.35)),hits=len(hit),median=float(np.median(d[d<radius])),
                fixed_fraction=float(np.mean(b<radius)),moving_fraction=float(np.mean(d<radius)),
                spread=np.sqrt(np.maximum(0,vals[::-1])).tolist(),
                tilt=float(np.rad2deg(np.arccos(np.clip(r[2,2],-1,1)))))


def register(fixed,moving,step=.22,turn=5,limit=10,extra=()):
    """Fit using only the training set. Return hypotheses in training score order."""
    base=voxel(fixed,.08)
    src=voxel(moving,.08)
    coarse=planes(base,.125)
    cloud=thin(voxel(src,.125),12000)
    guesses=list(extra)+hypotheses(base,src,step,turn,limit)
    opts=[]
    for r,c in guesses:
        r,c,_=fit(cloud,coarse,r,c,.35,10)
        d=coarse[1].query(cloud@r.T+c,distance_upper_bound=.16)[0]
        score=np.maximum(0,1-d/.16).sum()
        if any(np.linalg.norm(c-t)<.22 and np.linalg.norm(logrot(r@q.T))<.065 for _,q,t in opts):
            continue
        opts.append((float(score),r,c))
    fine=planes(fixed,.052)
    answers=[]
    for _,r,c in sorted(opts,key=lambda z:-z[0])[:4]:
        r,c,cond=fit(thin(src,30000),fine,r,c,.175,12)
        d=fine[1].query(src@r.T+c,distance_upper_bound=.09)[0]
        score=np.maximum(0,1-d/.09).sum()
        if any(np.linalg.norm(c-t)<.2 and np.linalg.norm(logrot(r@q.T))<.05 for _,q,t,_ in answers):
            continue
        answers.append((float(score),r,c,cond))
    return sorted(answers,key=lambda z:-z[0])

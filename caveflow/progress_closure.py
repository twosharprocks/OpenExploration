"""Compare separately solved paths in a fixed frame. Never refit the evaluated region."""
import numpy as np
from .refine_evidence import require

def similarity(source,target):
    """Map row vectors as s * X @ R + t. Reject line-like control groups."""
    x,y=np.asarray(source,float),np.asarray(target,float)
    require(x.shape==y.shape and x.ndim==2 and x.shape[1]==3 and len(x)>=6 and
            np.isfinite(x).all() and np.isfinite(y).all(),'Need six paired finite control positions')
    a,b=x-x.mean(0),y-y.mean(0)
    u,d,v=np.linalg.svd(a.T@b)
    require(d[0]>0 and d[1]>.001*d[0],'Insufficient lateral spread')
    sign=np.array([1.,1.,np.linalg.det(u@v)])
    r=(u*sign)@v
    s=float(d@sign/(a*a).sum())
    return s,r,y.mean(0)-s*x.mean(0)@r

def compare_centres(x,y,rot1,rot2,control):
    x,y=np.asarray(x,float),np.asarray(y,float)
    control=np.asarray(control,bool)
    require(control.shape==(len(x),) and (~control).any() and x.shape==y.shape,'Separate controls and checks')
    s,r,t=similarity(x[control],y[control])
    delta=s*x@r+t-y
    rel=np.swapaxes(rot2,1,2)@r.T@rot1
    angle=np.degrees(np.arccos(np.clip((np.trace(rel,axis1=1,axis2=2)-1)/2,-1,1)))
    return (s,r,t),delta,angle

def shared_tracks(first,second,names,min_views=3):
    """Return mutually unambiguous tracks using only observations from test cameras."""
    hits={}
    for n in names:
        a,b=first.find_image_with_name(n),second.find_image_with_name(n)
        require(a.image_id==b.image_id and len(a.points2D)==len(b.points2D),'Feature database mismatch')
        for u,v in zip(a.points2D,b.points2D):
            if u.has_point3D() and v.has_point3D():
                require(np.array_equal(u.xy,v.xy),'Incompatible feature order')
                k=(u.point3D_id,v.point3D_id)
                hits[k]=hits.get(k,0)+1
    from collections import Counter
    l=Counter(i for i,j in hits)
    r=Counter(j for i,j in hits)
    return [(i,j,n) for (i,j),n in hits.items() if n>=min_views and l[i]==r[j]==1]

def quantiles(values):
    a=np.asarray(values)
    require(a.ndim==1 and np.isfinite(a).all() and (a>=0).all(),'Invalid residuals')
    if not len(a):return dict(n=0)
    p=np.percentile(a,[50,90,95,100])
    return dict(n=len(a),median=float(p[0]),p90=float(p[1]),p95=float(p[2]),maximum=float(p[3]))

def rock_frame(x,y,cell=.25,tol=.10):
    """Reduce each occupied target cell to one representative before a robust similarity fit."""
    x,y=np.asarray(x,float),np.asarray(y,float)
    require(x.shape==y.shape and x.ndim==2 and x.shape[1]==3 and cell>0 and tol>0
            and np.isfinite(x).all() and np.isfinite(y).all(),'Check anchor rocks')
    groups={}
    for i,q in enumerate(np.floor(y/cell)):
        groups.setdefault(tuple(q),[]).append(i)
    representatives=[]
    for group in groups.values():
        points=y[group]
        representatives.append(group[np.linalg.norm(points-np.median(points,axis=0),axis=1).argmin()])
    require(len(representatives)>=12,'Too few anchor cells')
    a,b=x[representatives],y[representatives]
    mask=np.ones(len(a),bool)
    for _ in range(5):
        s,r,t=similarity(a[mask],b[mask])
        d=np.linalg.norm(s*a@r+t-b,axis=1)
        keep=d<=min(tol,max(.01,np.median(d)*3))
        require(keep.sum()>=max(12,.7*len(d)),'Unstable rock controls')
        if np.array_equal(keep,mask):break
        mask=keep
    return similarity(a[mask],b[mask]),int(mask.sum()),len(a)

def closure(centres,angles,points,errors,tol=.10):
    """Local screening only. Use occupied cells to reduce dense texture bias."""
    require(len(centres)==len(angles) and len(points)==len(errors) and np.isfinite(tol) and tol>0,'Check evidence')
    cells={}
    for k,v in zip(np.floor(np.asarray(points)/.25),errors):
        cells.setdefault(tuple(k),[]).append(v)
    bins=[np.median(v) for v in cells.values()]
    cam,rot,rocks,grid=map(quantiles,(centres,angles,errors,bins))
    ok=(cam['n']>=12 and grid['n']>=12 and cam['p90']<=tol and rot['p90']<=2. and grid['p90']<=tol)
    return dict(centres_m=cam,angles_deg=rot,tracks_m=rocks,cells_m=grid,passes=bool(ok),tolerance_m=tol)

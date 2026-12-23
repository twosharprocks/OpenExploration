"""Fixed-pose photographic checks. No reference mesh or survey targets enter scoring."""
import numpy as np
from .refine_evidence import require
from .section_check import intersect


def tracks(model, sets, frame, *, endpoints=False):
    """Triangulate each view split separately, then predict the other pixels."""
    cam={}
    for i in model.reg_image_ids():
        im=model.images[i]
        if im.name not in sets:
            continue
        k=im.camera.calibration_matrix()
        matrix=im.cam_from_world().matrix()
        cam[i]=(sets[im.name],im,im.projection_center(),matrix[:,:3].T@np.linalg.inv(k),k@matrix)
    rows=[]
    for pid,point in model.points3D.items():
        if len(point.track.elements)<4:
            continue
        rays={'A':[],'B':[]}
        for e in point.track.elements:
            if e.image_id in cam:
                side,im,c,p,m=cam[e.image_id]
                uv=im.point2D(e.point2D_idx).xy
                rays[side].append((c,p@[uv[0],uv[1],1.],m,uv))
        if min(map(len,rays.values()))<2:
            continue
        a,b=[intersect([r[0] for r in v],[r[1] for r in v]) for v in rays.values()]
        if a is None or b is None:
            continue
        error=[]
        for x,side in ((a,'B'),(b,'A')):
            for _,_,m,uv in rays[side]:
                q=m@np.r_[x,1.]
                error.append(np.linalg.norm(q[:2]/q[2]-uv) if q[2]>0 else 1e6)
        mid=((a+b)/2@np.array(frame['rotation']))*frame['scale']+frame['offset']
        row=(*mid,np.linalg.norm(a-b)*frame['scale'],np.median(error),pid)
        if endpoints:
            pair=np.stack([a,b])@np.array(frame['rotation'])*frame['scale']+frame['offset']
            row=(*row,*pair.ravel())
        rows.append(row)
    return np.asarray(rows,float).reshape(-1,12 if endpoints else 6)


def sample(vertices,faces,count=4096,seed=361):
    t=vertices[faces].astype(float)
    normal=np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0])
    area=np.linalg.norm(normal,axis=1)
    require(np.isfinite(area).all() and area.sum()>0,'Empty or invalid patch')
    rng=np.random.default_rng(seed)
    i=rng.choice(len(t),count,p=area/area.sum())
    xyz=(rng.dirichlet([1.,1.,1.],size=count)[:,:,None]*t[i]).sum(1)
    return xyz,normal[i]/area[i,None]


def paired_points(x,y,nx,ny,width=.05):
    """One mutual nearest pair per cell. Keep both original measurements."""
    from scipy.spatial import cKDTree
    require(min(len(x),len(y))>0 and width>0,'Missing split or invalid width')
    d,j=cKDTree(y).query(x,workers=4)
    back=cKDTree(x).query(y,workers=4)[1]
    aligned=np.einsum('ij,ij->i',nx,ny[j])>=np.cos(np.deg2rad(40))
    kept=np.flatnonzero((d<=.04)&(back[j]==np.arange(len(x)))&aligned)
    order=kept[np.argsort(d[kept],kind='stable')]
    unique=np.unique(np.floor(x[order]/width).astype(np.int64),axis=0,return_index=True)[1]
    a=order[unique]
    return a,j[a]


def profile(dist):
    if not len(dist):
        return dict(n=0)
    q=np.quantile(dist,[.5,.9])
    return dict(n=len(dist),median=float(q[0]),p90=float(q[1]))


def agreement(distance):
    require(distance.ndim==2 and distance.shape[0]==2 and distance.shape[1]>0 and
            np.isfinite(distance).all() and np.min(distance)>=0,'Expected both sets of distances')
    # Both clouds must support the same locations. Never drop missing areas.
    worst=distance.max(axis=0)
    q=profile(worst)
    q.update(within_10cm=float((worst<=.10).mean()),
             passes=q['median']<=.04 and q['p90']<=.10)
    return q


def evaluate(distance,negative,baseline,patch,conflict):
    """One rule for the whole proposed group, including any unsupported tails."""
    require(baseline.shape==patch.shape and baseline.ndim==2 and baseline.shape[0]==2 and
            all(np.isfinite(t).all() and (t>=0).all() for t in (baseline,patch)),
            'Invalid paired check samples')
    shape=agreement(distance)
    controls=[agreement(d) for d in negative]
    require(len(controls)==2 and 0<=conflict<=1,'Need two displaced controls and a conflict fraction')
    gains=int(((baseline>.10).all(axis=0)&(patch<=.10).all(axis=0)).sum())
    if not shape['passes']:
        status='insufficient_support'
    elif conflict>.10:
        status='depth_conflict'
    elif any(c['passes'] for c in controls):
        status='ambiguous'
    elif gains==0:
        status='no_confirmed_gain'
    else:
        status='supported'
    return dict(status=status,shape=shape,controls=controls,paired_gain=gains,
                conflict_fraction=float(conflict))

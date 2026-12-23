"""Associate timestamped image features with the local LiDAR surface for diagnosis."""
import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation, Slerp
from .odometry import Sweeps


def associate(cache,preview,camera,lag=0.):
    s=Sweeps(cache)
    track=np.load(preview)
    m,t=track['pose'],track['time']
    if not np.array_equal(t,s.mid):
        raise ValueError('Laser times disagree')
    v=np.gradient(m[:,:,3],t,axis=0)
    a=np.load(camera)
    u=a['uv'];k=a['K'];ext=a['extrinsic']
    times=(a['stamp']-s.packet[0,1])*1e-9+lag
    if times[0]<t[0] or times[-1]>t[-1]:
        raise ValueError('Camera outside laser coverage')
    centre=np.array([np.interp(times,t,axis) for axis in m[:,:,3].T]).T
    rot=Slerp(t,Rotation.from_matrix(m[:,:,:3]))(times).as_matrix()
    world=np.full((len(u),3),np.nan)
    start=0
    for i,(sec,count) in enumerate(zip(times,a['counts'])):
        idx=slice(start,start+count)
        start+=count
        points=[]
        for j in np.flatnonzero(abs(t-sec)<.48):
            x,dt,_=s.scan(j)
            points.append(x@m[j,:,:3].T+m[j,:,3]+dt[:,None]*v[j])
        p=np.vstack(points)
        q=(p-centre[i])@rot[i]@ext[:3,:3].T+ext[:3,3]
        q=q@k.T
        ok=(q[:,2]>.25)&(q[:,2]<10)
        q,p=q[ok],p[ok]
        uv=q[:,:2]/q[:,2:]
        d,ind=cKDTree(uv).query(u[idx],k=5,distance_upper_bound=12)
        if len(p)<5:continue
        near=p[np.minimum(ind,len(p)-1)]
        typical=np.median(near,axis=1)
        good=(d[:,3]<12)&(np.median(np.linalg.norm(near-typical[:,None],axis=2),axis=1)<.085)
        world[idx][good]=typical[good]
    return dict(xyz=world,sec=np.repeat(times,a['counts']),uv=u,sift=a['sift'])

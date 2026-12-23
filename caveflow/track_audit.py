"""Compare reciprocal odometry, level the midpoint trajectory and sample rock for registration."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter1d
from .odometry import Sweeps, logrot, rotation, voxel
from .__main__ import write, sha


def tr(r):
    return r.swapaxes(-2,-1)


def relative(p, i, j):
    r = tr(p[i,:,:3])
    return r@p[j,:,:3], np.einsum("...ij,...j->...i",r,p[j,:,3]-p[i,:,3])


def discrepancy(p,q,i,j):
    a,b = relative(p,i,j)
    c,d = relative(q,i,j)
    return (np.linalg.norm(b-d,axis=-1),
            np.rad2deg(np.linalg.norm(logrot(tr(a)@c),axis=-1)))


def midpoint(p,q,gravity,sigma):
    """Average body increments on SO(3), then correct tilt using low-pass acceleration."""
    a,b = relative(p,slice(None,-1),slice(1,None))
    c,d = relative(q,slice(None,-1),slice(1,None))
    inc = a@rotation(.5*logrot(tr(a)@c))
    r = [p[0,:,:3]]
    for m in inc:
        r.append(r[-1]@m)
    r = np.array(r)
    up = gaussian_filter1d(np.einsum("ijk,ik->ij",r,gravity),sigma,axis=0)
    if np.any(np.linalg.norm(up,axis=1)<5) or np.any(up[:,2]<0):
        raise ValueError("Unusable gravity reference")
    up /= np.linalg.norm(up,axis=1)[:,None]
    axis = np.cross(up,[0.,0.,1.])
    norm = np.linalg.norm(axis,axis=1)
    r = rotation(axis*(np.arctan2(norm,up[:,2])/np.maximum(norm,1e-12))[:,None])@r
    x = np.cumsum(np.einsum("ijk,ik->ij",r[:-1],(b+d)*.5),axis=0)
    return np.dstack([r,np.vstack([np.zeros(3),x])])


def samples(s,pose,step=.045):
    v = np.gradient(pose[:,:,3],s.mid,axis=0)
    parts = [[],[]]
    for i,p in enumerate(pose):
        x,dt,held = s.scan(i)
        for j,mask in enumerate((~held,held)):
            ids = np.flatnonzero(mask)
            ids = ids[np.linspace(0,len(ids)-1,min(len(ids),[800,120][j]),dtype=int)]
            y = x[ids]@p[:,:3].T+p[:,3]+dt[ids,None]*v[i]
            parts[j].append(np.column_stack([y,np.full(len(y),s.mid[i])]).astype('f4'))
    # Preserve temporal information on revisits.
    return [np.vstack([voxel(np.vstack(group[i:i+100]),step)
                       for i in range(0,len(group),100)]) for group in parts]


def audit(cache,forward,reverse,output):
    s = Sweeps(cache)
    runs = [json.loads((path/'run.json').read_bytes()) for path in [forward,reverse]]
    if any(run["cache"]!=sha(cache/'decode.json') or run['reverse']!=bool(i)
           or run['lag']!=0 for i,run in enumerate(runs)):
        raise ValueError("Need reciprocal zero-lag tracks for this cache")
    f,g = [np.load(path/'track.npz') for path in [forward,reverse]]
    if not all(np.array_equal(o['time'],s.mid) for o in (f,g)):
        raise ValueError("Incomplete or inconsistent sweep times")
    p,q = f['pose'],g['pose']
    t = s.mid
    st = f['stats']
    n = len(p)
    hz = 1/np.median(np.diff(t))
    h = int(round(hz*5))
    if n<=h:
        raise ValueError("Need more than five seconds")
    m = midpoint(p,q,s.gravity,hz*2.5)
    d,angle = discrepancy(p,q,0,np.arange(n))
    local,deg = discrepancy(p,q,np.arange(n-h),np.arange(h,n))
    a = gaussian_filter1d(np.einsum('ijk,ik->ij',p[:,:,:3],s.gravity),hz*2.5,axis=0)
    tilt = np.rad2deg(np.arctan2(np.linalg.norm(a[:,:2],axis=1),a[:,2]))
    out = dict(seconds=t[-1]+.05,forward_end_m=d[-1],max_m=d.max(),end_angle_deg=angle[-1],
               worst5_m=local.max(),worst5_start_s=t[local.argmax()],worst5_deg=deg.max(),
               worst5_deg_start_s=t[deg.argmax()],tilt95_deg=np.percentile(tilt,95),
               typical_m=np.median(st[1:,3]),support=np.median(st[1:,2]),
               weak_sweeps=int((st[1:,2]<.5).sum()),rejected_steps=int((st[1:,8]==0).sum()),
               back_rejected=int((g['stats'][:-1,8]==0).sum()),
               count=n,imu=len(s.it),min_imu_s=s.it[0],imu_max_interval_s=np.diff(s.it).max(),
               sweep_max_interval_s=np.diff(t).max(),seq_gaps=int(sum(np.sum(np.diff(x[:,0])!=1) for x in (s.packet,s.imu))),
               source=json.loads((cache/'decode.json').read_bytes())['sha256'])
    output.mkdir(parents=True,exist_ok=False)
    np.savez(output/'preview.npz',pose=m,time=t)
    with (output/'diagnostics.csv').open('x',newline='') as fp:
        w=csv.writer(fp)
        w.writerow("sec start_delta_m start_delta_deg five_s_m five_s_deg tilt_deg held_med_m held_under_10cm gyro_correction_deg condition".split())
        for i in range(n):
            w.writerow([round(float(z),6) if z is not None else '' for z in
                (t[i],d[i],angle[i],local[i] if i<n-h else None,deg[i] if i<n-h else None,
                 tilt[i],st[i,3] if i else None,st[i,2] if i else None,np.rad2deg(st[i,7]),st[i,8])])
    train,test=samples(s,m)
    np.save(output/'fit.npy',train)
    np.save(output/'check.npy',test)
    write(output/'audit.json',out)
    return out


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('cache','forward','reverse','output'):
        p.add_argument(name,type=Path)
    from .storage import parse_paths
    print(audit(**vars(parse_paths(p, cached="cache", writes="output"))))


if __name__=='__main__':
    main()

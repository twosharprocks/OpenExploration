"""Experimental local LiDAR odometry. Keep each scanner restart in its own frame."""
import argparse
import json
from pathlib import Path
from collections import deque
import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation
from .__main__ import write, sha


def rotation(v):
    return Rotation.from_rotvec(v).as_matrix()


def logrot(r):
    return Rotation.from_matrix(r).as_rotvec()


def level(up):
    up = np.asarray(up, dtype=float)
    up = up / np.linalg.norm(up)
    return Rotation.align_vectors([0.,0.,1.], up)[0].as_matrix()


def voxel(x, step):
    if not len(x) or not np.isfinite(step) or step<=0:
        raise ValueError("Require non-empty samples and a positive voxel size")
    bins = np.floor(x[:,:3]/step).astype(np.int64)
    if np.abs(bins).max() >= 2**20:
        raise ValueError("Local coordinates too large")
    keys = (bins[:,0] << 42) + (bins[:,1] << 21) + bins[:,2]
    return x[np.unique(keys,return_index=True)[1]]


class Sweeps:
    def __init__(self, cache, lag=0., minimum=.38, maximum=18.):
        meta = json.loads((cache/"decode.json").read_bytes())
        a = np.load(cache/"timing.npz", allow_pickle=False)
        self.packet, self.imu, self.motion = a["sweeps"], a["imu"], a["motion"]
        self.raw = np.memmap(cache/"returns.f32",mode="r",dtype="<f4").reshape(-1,6)
        if len(self.raw) != meta["returns"] or len(self.packet) != meta["sweeps"]:
            raise ValueError("Incomplete cache")
        t0 = self.packet[0,1]
        self.t = (self.packet[:,1]-t0)*1e-9
        self.it = (self.imu[:,1]-t0)*1e-9
        self.minimum, self.maximum = minimum,maximum
        self.mid = self.t + .05
        if np.any(np.diff(self.it)<=0) or np.any(np.diff(self.t)<=0):
            raise ValueError("Sensor time reversal")
        g = self.motion[:,:3]
        integral = np.vstack([np.zeros(3),np.cumsum((g[:-1]+g[1:])*.5*np.diff(self.it)[:,None],axis=0)])
        grid = self.mid[:,None]+np.linspace(-.05,.05,21)+lag
        self.angles = np.stack([np.interp(grid,self.it,x) for x in integral.T],axis=-1)
        self.bins = rotation((self.angles-self.angles[:,10:11]).reshape(-1,3)).reshape(-1,21,3,3)
        self.gravity = np.array([v[:,3:].mean(0) if len(v) else np.zeros(3) for v in
                       np.split(self.motion,np.searchsorted(self.it,self.t[1:]))])

    def scan(self,i):
        off,n = self.packet[i,3:5]
        a = self.raw[off:off+n]
        rr = np.einsum("ij,ij->i",a[:,:3],a[:,:3])
        ids = np.flatnonzero((rr>self.minimum**2)&(rr<self.maximum**2))
        d = a[ids,3].astype(float)
        idx = np.clip(np.rint(d*200).astype(int),0,20)
        xyz = np.einsum("ijk,ik->ij",self.bins[i,idx],a[ids,:3])
        # Acquisition-order subsample withheld from both registration and target map.
        test = ((ids + i*7) % 11 == 0)
        return xyz, d-.05, test


def planes(points, step):
    p = voxel(points,step)
    if len(p)<40:
        raise ValueError("Insufficient distinct local returns")
    tree = cKDTree(p)
    _,idx = tree.query(p,k=10)
    y = p[idx]
    y -= y.mean(axis=1,keepdims=True)
    eig,vec = np.linalg.eigh(y.transpose(0,2,1)@y)
    quality = np.clip((eig[:,1]-eig[:,0])/np.maximum(eig[:,2],1e-9),0,1)
    return p,tree,vec[:,:,0],quality


def fit(x, target, r, c, gate=.16, iterations=5, orientation=None, lever=0.):
    """Iteratively reweighted point-to-plane fit with a small tangential stabiliser."""
    p,tree,normals,weights = target
    condition = 0.
    for j in range(iterations):
        y = x@r.T
        d,idx = tree.query(y+c,distance_upper_bound=gate)
        good = d<gate
        if good.sum()<35:
            return r,c,0.
        k = idx[good]
        n = normals[k]
        offset = y[good]+c-p[k]
        residual = np.einsum("ij,ij->i",offset,n)
        w = (.05+weights[k])/(1+(residual/(.018 if j>0 else .035))**2 + (d[good]/.12)**2)
        a = np.column_stack([np.cross(y[good],n),n])
        aw = a.T*w
        h = aw@a
        g = aw@residual
        if orientation is not None and lever>0:
            strength=lever**2*w.sum()
            h[:3,:3]+=np.eye(3)*strength
            g[:3]+=strength*logrot(r@orientation.T)
        h.flat[::7] += .0005*w.sum()
        scaled = h/np.sqrt(np.outer(h.diagonal(),h.diagonal()))
        condition = float(np.linalg.eigvalsh(scaled)[0])
        delta = -np.linalg.solve(h,g)
        if np.linalg.norm(delta[:3])>.12 or np.linalg.norm(delta[3:])>.18:
            return r,c,0.
        r = rotation(delta[:3])@r
        c = c+delta[3:]
        if np.linalg.norm(delta)<.0004:
            break
    return r,c,condition


def track(cache,output,reverse=False,lag=0.,minimum=.38,step=.045,limit=None,progress=None):
    if not (0 < minimum < 18 and step>0 and np.isfinite([step,lag]).all()):
        raise ValueError("Invalid track settings")
    if output.exists() or output.resolve().is_relative_to(cache.resolve()):
        raise ValueError("Choose a fresh directory outside the input cache")
    s = Sweeps(cache,lag,minimum)
    idx = np.arange(len(s.t))[:limit]
    if reverse:
        idx = idx[::-1]
    r = level(s.motion[-120:,3:].mean(0) if reverse else s.motion[:120,3:].mean(0))
    c = np.zeros(3)
    vel = np.zeros(3)
    memory = deque(maxlen=10)
    poses, stats = [], []
    target = None
    for j,i in enumerate(idx):
        if progress and (j % max(20,len(idx)//100)==0 or j+1==len(idx)):
            progress(f"Tracking sweep {j+1:,} of {len(idx):,}")
        xyz,dt,test = s.scan(i)
        if len(xyz)<120 or test.sum()<5:
            raise ValueError(f"Insufficient rock returns at sweep {i}")
        base = xyz[~test]
        sample = np.linspace(0,len(base)-1,min(850,len(base)),dtype=int)
        tt = dt[~test][sample,None]
        raw = base[sample]
        gyro_delta = np.zeros(3)
        if j:
            prev = idx[j-1]
            duration = s.mid[i]-s.mid[prev]
            gyro_delta = s.angles[i,10]-s.angles[prev,10]
            pred = r@rotation(gyro_delta)
            old = c
            # Use the last translation estimate to compensate motion during each revolution.
            r,c,condition = fit(raw+tt*(vel@pred),target,pred,c+vel*duration)
            current = (c-old)/duration
            correction = np.linalg.norm(logrot(pred.T@r))
            vel = .25*vel+.75*current
            hold = xyz[test]@r.T+c+dt[test,None]*vel
            dist,_ = target[1].query(hold)
            ratio = np.mean(dist<.10)
            median,p90 = np.percentile(dist,[50,90])
        else:
            condition,ratio,median,p90,correction = 1.,1.,0.,0.,0.
            current = np.zeros(3)
        poses.append(np.column_stack((r,c)))
        stats.append([len(xyz),test.sum(),ratio,median,p90,np.linalg.norm(current),
                      np.linalg.norm(gyro_delta),correction,condition])
        if not j or j-last>=5 or np.linalg.norm(c-anchor)>.11 or np.linalg.norm(r-orient)>.20:
            keep = np.linspace(0,len(base)-1,min(1900,len(base)),dtype=int)
            memory.append(base[keep]@r.T+c+dt[~test][keep,None]*vel)
            target = planes(np.vstack(memory),step)
            anchor,orient,last = c,r,j
    order = np.argsort(idx)
    pose,stats = np.array(poses)[order],np.array(stats)[order]
    output.mkdir(parents=True)
    np.savez(output/"track.npz",pose=pose,stats=stats,time=s.mid[:len(idx)])
    info = dict(cache=sha(cache/"decode.json"),method="rolling plane ICP + gyro deskew",
                reverse=reverse,lag=lag,minimum=minimum,step=step,sweeps=len(idx),
                stats=["returns","held","under10cm","median_m","p90_m","speed_mps","gyro_rad","correction_rad","conditioning"],
                path_m=float(np.linalg.norm(np.diff(pose[:,:,3],axis=0),axis=1).sum()),
                typical_m=float(np.median(stats[:,3])),below_half=int((stats[:,2]<.5).sum()))
    write(output/"run.json",info)
    return info


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cache",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--reverse",action="store_true")
    p.add_argument("--minimum",type=float,default=.38)
    p.add_argument("--lag",type=float,default=0.)
    p.add_argument("--step",type=float,default=.045)
    from .storage import parse_paths
    print(track(**vars(parse_paths(p, cached="cache", writes="output"))))


if __name__=="__main__":
    main()

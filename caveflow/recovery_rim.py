"""Test original boundary faces directly against archived depth observations."""
import argparse
from pathlib import Path
import numpy as np
from .recovery_mesh import (read,write,sha,get_mesh,owner,checked,verify_poses,
                            votes,cluster_filter)
from .whole import oriented
from .surface_guard import save_mesh


def shared_edges(f,base,n):
    def keys(faces):
        e = np.sort(faces[:,[[0,1],[1,2],[2,0]]],axis=2)
        return e[:,:,0].astype(np.int64)*n+e[:,:,1]
    return np.isin(keys(f),keys(base)).any(1)


def probes(v,f):
    tri = v[f]
    delta = tri-np.roll(tri,1,axis=1)
    mid = tri-delta*.5
    points = np.concatenate([tri,mid,tri.mean(1,keepdims=True)],axis=1)
    area = np.linalg.norm(np.cross(delta[:,0],delta[:,1]),axis=1)*.5
    return points,np.linalg.norm(delta,axis=2).max(1),area


def covered(h,v,a,hh,vv,aa):
    # No duplicate votes. The second bank excludes every selected camera.
    return ((h+hh>=3)&(np.maximum(a,aa)>=3)&(v+vv<=np.maximum(1,(h+hh)//3)))


def recover(trial,work,out):
    from scipy.spatial import cKDTree
    meta,merge,sel = checked(trial,work)
    names = verify_poses(trial,work,sel)
    frame = merge["transform"]
    v,c,f = get_mesh(trial/"model/candidate.ply")
    kept = np.load(trial/"model/keep.npy")
    ids = np.flatnonzero(~kept)
    tags = owner(trial)(v[f[ids]].mean(1))
    ix = np.isin(tags,list(sel["groups"]))
    ids,tags = ids[ix],tags[ix]
    points,edge,area = probes(v,f[ids])
    tree = cKDTree(oriented(trial/"merged/merged.ply")["xyz"])
    dist = tree.query(points,workers=4)[0]
    mask = (edge<=meta["max_edge"])&(area>0)
    ids,tags,points,area,dist = (x[mask] for x in (ids,tags,points,area,dist))
    out.mkdir(parents=True)
    rim = shared_edges(f[ids],f[kept],len(v))
    pts = points.reshape(-1,3)
    unique,idx = np.unique(pts,axis=0,return_inverse=True)
    idx = idx.reshape(-1,7)
    print(len(ids),"rejected faces,",len(unique),"distinct probes",flush=True)
    high = votes(unique,work/"high",frame,tolerance=.035)
    low = votes(unique,trial/"bank",frame,skip=names,tolerance=.035)
    screened = covered(*high,*low)[idx]
    # Each point either has existing 6 cm fusion support or must have at
    # least three corroborating depth observations and angular diversity.
    good = ((dist<=meta["tolerance"])|screened).all(1)&screened[:,-1]
    keep = np.zeros(len(ids),bool)
    dest = out/"patches"
    dest.mkdir()
    manifest = {}
    for group in sel["groups"]:
        selids = np.flatnonzero((tags==group)&good)
        keep[selids] = cluster_filter(f[ids[selids]],area[selids],rim[selids])
        local = np.flatnonzero((tags==group)&keep)
        print(group,len(selids),len(local),float(area[local].sum()),flush=True)
        if len(local):
            label = group+"-rim"
            path = dest/(label+".ply")
            save_mesh(path,v,c,f[ids[local]])
            manifest[label] = dict(area_m2=float(area[local].sum()),faces=len(local),sha256=sha(path))
    with (out/"rim.npz").open("xb") as stream:
        np.savez_compressed(stream,ids=ids,labels=tags,area=area,keep=keep,high=np.stack(high),
                other=np.stack(low),idx=idx,rim=rim,dist=dist,good=good)
    write(dest/"index.json",manifest)
    write(out/"evidence.json",dict(selection=sha(work/"views.json"),baseline=meta["outputs"]["supported.ply"],
          code=sha(Path(__file__)),rim=sha(out/"rim.npz"),depth=sha(work/"high/bank.json"),frame=frame))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("trial","work","out"):
        p.add_argument(arg,type=Path)
    from .storage import parse_paths
    args=parse_paths(p)
    recover(args.trial,args.work,args.out)

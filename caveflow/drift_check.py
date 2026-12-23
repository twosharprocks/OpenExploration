"""Score whole withheld tracks using a further withheld view per point."""
import argparse
import json
from pathlib import Path
import numpy as np

from .__main__ import sha,write
from .spans import save_table


def rays(xy, index, cameras, rotations):
    """World unit rays and corresponding nominal focal lengths in pixels."""
    directions = np.ones((len(xy),3))
    f = np.zeros(len(xy))
    for k in np.unique(index):
        mask = index==k
        camera = cameras[k]
        directions[mask,:2] = camera.cam_from_img(xy[mask])
        f[mask] = camera.mean_focal_length()
    directions /= np.linalg.norm(directions,axis=1)[:,None]
    return np.einsum("ni,nij->nj",directions,rotations),f


def intersect(origins, directions, groups, n):
    """Least squares intersection by perpendicular ray distance, in batches."""
    normal = np.eye(3)[None,:,:] - directions[:,:,None]*directions[:,None,:]
    lhs,rhs = np.zeros((n,3,3)),np.zeros((n,3))
    np.add.at(lhs,groups,normal)
    np.add.at(rhs,groups,np.einsum("nij,nj->ni",normal,origins))
    w,v = np.linalg.eigh(lhs)
    stable = w[:,0]>w[:,-1]*1e-6
    point = np.full((n,3),np.nan)
    point[stable] = np.linalg.solve(lhs[stable],rhs[stable,:,None])[:,:,0]
    return point


def score(centres,directions,groups,test,focals):
    """One test observation in group order. Penalise invalid estimates explicitly."""
    train = np.ones(len(groups),bool)
    train[test] = False
    if not np.array_equal(groups[test],np.arange(len(test))):
        raise ValueError("Need one test observation per group")
    xyz = intersect(centres[train],directions[train],groups[train],len(test))
    v = xyz-centres[test]
    angle = np.arctan2(np.linalg.norm(np.cross(v,directions[test]),axis=1),
                       np.sum(v*directions[test],axis=1))
    err = angle*focals[test]
    err[~np.isfinite(err)|(angle>=np.pi/2)] = np.inf
    return err


def camera_set(pc, rec, candidate):
    if candidate is None:
        return {k:c for k,c in rec.cameras.items()}
    out = {}
    for k,c in rec.cameras.items():
        item = candidate["cameras"][str(k)]
        obj = pc.Camera.create_from_model_name(k,item["model"],item["params"][0],c.width,c.height)
        obj.params = np.array(item["params"])
        if not obj.verify_params():
            raise ValueError("Bad camera parameters")
        out[k] = obj
    return out


def pose_arrays(rec, names, candidate):
    ims = [rec.find_image_with_name(n) for n in names]
    idx = np.asarray([im.camera_id for im in ims])
    if candidate is None:
        return (np.stack([im.projection_center() for im in ims]),
                np.stack([im.cam_from_world().rotation.matrix() for im in ims]),idx)
    return (np.array([candidate["poses"][n]["centre"] for n in names]),
            np.array([candidate["poses"][n]["world_to_camera"] for n in names]),idx)


def stats(error):
    order = np.sort(error)
    def q(p):
        x = order[int(p*(len(order)-1))]
        return float(x) if np.isfinite(x) else None
    return dict(count=len(order),median=q(.5),p90=q(.90),invalid=int(np.sum(~np.isfinite(error))),
                over10=int(np.sum(error>10)))


def check(pc,model,trial,out):
    meta = json.loads((trial/"run.json").read_bytes())
    if (not meta["source"] or
            any(sha(model/name)!=digest for name,digest in meta["source"].items()) or
            sha(trial/"candidate.json")!=meta["candidate"]):
        raise ValueError("Input hashes differ from trial")
    current = json.loads((trial/"candidate.json").read_bytes())
    rec = pc.Reconstruction(model)
    names = sorted(k for k,v in current["poses"].items() if "centre" in v)
    indices = {name:i for i,name in enumerate(names)}
    pids,groups,frames,test,xy = [],[],[],[],[]
    for pid in current["held_out"]:
        point = rec.points3D[pid]
        observations = sorted((el.image_id,el.point2D_idx) for el in point.track.elements)
        if len(observations)<4:
            continue
        test.append(len(xy)+pid%len(observations))
        for image_id,k in observations:
            im = rec.images[image_id]
            xy.append(im.points2D[k].xy.copy())
            frames.append(indices[im.name])
            groups.append(len(pids))
        pids.append(pid)
    if len(pids)<10:
        raise ValueError("Insufficient withheld tracks with four views")
    test,groups,xy,frames = map(np.asarray,(test,groups,xy,frames))
    def trial_error(candidate):
        c,r,ids = pose_arrays(rec,names,candidate)
        cameras = camera_set(pc,rec,candidate)
        directions,f = rays(xy,ids[frames],cameras,r[frames])
        # Use the original focal lengths in both tests to avoid rewarding a smaller focal.
        return c[frames],directions,f
    c,v,f = trial_error(None)
    before = score(c,v,groups,test,f)
    revised,w,_ = trial_error(current)
    after = score(revised,w,groups,test,f)
    out.mkdir(parents=True)
    save_table(out/"points.csv",[dict(track=pid,test_image=names[frames[test[i]]],
        before_px_equiv=before[i],after_px_equiv=after[i]) for i,pid in enumerate(pids)])
    a,b = stats(before),stats(after)
    gate = all(b[k] is not None and a[k] is not None and b[k]<=a[k] for k in a)
    improved = gate and b["median"]<a["median"]
    summary = dict(before=a,after=b,short_tracks=len(current["held_out"])-len(pids),
        status="IMAGE CHECK IMPROVED" if improved else "REVIEW",candidate=meta["candidate"],
        note="Angular error times original focal length. Photo agreement only, no scale validation.",
        code=sha(Path(__file__)),table=sha(out/"points.csv"))
    write(out/"run.json",summary)
    print(summary)
    return 0 if improved else 2


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("model","trial","out"):
        p.add_argument(name,type=Path)
    from .storage import parse_paths
    args=parse_paths(p)
    try:
        import pycolmap as pc
        if args.out.exists() or any(args.out.resolve().is_relative_to(v.resolve()) for v in (args.model,args.trial)):
            raise ValueError("Use a fresh external output directory")
        return check(pc,args.model,args.trial,args.out)
    except (ValueError,OSError,ImportError,KeyError,RuntimeError) as e:
        p.error(str(e))


if __name__=="__main__":
    raise SystemExit(main())

"""Plan repeat stereo from weak coverage without fitting any pose to a target."""
import argparse
import json
from pathlib import Path

import numpy as np
from .__main__ import sha, write


def depth_map(path, expected):
    """COLMAP single-channel photometric depth. Zero means unknown."""
    if sha(path) != expected:
        raise ValueError("Depth checksum mismatch " + str(path))
    with path.open("rb") as f:
        header = f.read(64).split(b"&", 3)
        if len(header) != 4 or header[2] != b"1":
            raise ValueError("Expected a 1-channel COLMAP depth map")
        w,h = map(int,header[:2])
        f.seek(sum(map(len,header[:3]))+3)
        data = np.fromfile(f,"<f4")
    if min(w,h)<=0 or w*h!=len(data):
        raise ValueError("Depth size mismatch")
    return data.reshape(h,w)


def project(points, pose, intrinsics, size, border=6):
    """World points in native COLMAP units. Output indices, pixel xy and depth."""
    x = points@pose[:,:3].T+pose[:,3]
    ids = np.flatnonzero(x[:,2]>0)
    uv = x[ids,:2]/x[ids,2:]*intrinsics[:2]+intrinsics[2:]
    good = ((uv>=border)&(uv<np.asarray(size)-border)).all(axis=1)
    return ids[good],uv[good].astype(int),x[ids[good],2]


def weights(depth, uv, predicted, scale):
    # Compare optical-axis depth in metres. Unknown pixels get a low priority.
    x,y = uv.T
    z = np.stack([depth[y+j,x+i] for i,j in [(0,0),(2,0),(-2,0),(0,2),(0,-2)]])
    valid = (z>0)&np.isfinite(z)
    delta = (z-predicted)*scale
    blocked = ((delta<-.12)&valid).sum(0)>=3
    consistent = ((abs(delta)<.08)&valid).sum(0)>=2
    return np.where(blocked,0.,np.where(consistent,1.,np.where(valid.any(0),.45,.24)))


def choose(scores, tracks, budget):
    """Pick targets with diminishing returns, adding connected stereo partners."""
    if budget<4 or not scores:
        raise ValueError("Need usable projections and at least four views")
    names = sorted(scores)
    matrix = np.array([scores[n] for n in names])
    if matrix.ndim!=2 or not np.isfinite(matrix).all() or matrix.min()<0:
        raise ValueError("Invalid scores")
    chosen = set()
    tally = np.zeros(matrix.shape[1])
    for _ in names:
        if len(chosen)>=budget:
            break
        value = matrix@(1/(1+(tally/2)**3))
        value[list(chosen)] = 0
        i = int(value.argmax())
        if value[i]<=0:
            break
        partners = [(len(tracks[names[i]] & tracks[name]),j)
                    for j,name in enumerate(names) if j!=i]
        partners = sorted([(a,j) for a,j in partners if a>=8],reverse=True)
        if len(partners)<3:
            matrix[i]=0
            continue
        batch = [i]+[j for _,j in partners[:4] if j not in chosen]
        if len(chosen)+len(batch)>budget:
            matrix[i]=0
            continue
        tally += matrix[batch].sum(0)
        chosen.update(batch)
    if len(chosen)<4:
        raise ValueError("No connected stereo neighbourhood")
    return sorted(names[i] for i in chosen)


def plan(bank, transform, targets, budget, distance=4.0):
    import pycolmap
    from scipy.spatial import cKDTree
    basis = json.loads((bank/"bank.json").read_bytes())
    if basis["missing"] or any(sha(bank/"sparse"/n)!=h for n,h in basis["sparse"].items()):
        raise ValueError("Incomplete or changed depth workspace")
    scale = float(transform["scale"])
    r,off = np.array(transform["rotation"]),np.array(transform["offset"])
    if not (0<scale<1e7 and r.shape==(3,3) and off.shape==(3,) and
            np.allclose(r.T@r,np.eye(3)) and np.isclose(np.linalg.det(r),1)):
        raise ValueError("Invalid metric frame")
    rec = pycolmap.Reconstruction(bank/"sparse")
    result = {}
    tracks = {}
    for group,points in targets.items():
        if not group.isalnum() or points.ndim!=2 or points.shape[1]!=3 or not len(points):
            raise ValueError("Expected named arrays of 3D target positions")
        native = (points-off)@r.T/scale
        tree = cKDTree(native)
        scores = {}
        for i in sorted(rec.reg_image_ids()):
            im = rec.images[i]
            center = im.projection_center()
            ids = np.asarray(tree.query_ball_point(center,distance/scale),int)
            if len(ids)<3:
                continue
            cam = im.camera
            if cam.model.name!="PINHOLE":
                raise ValueError("Use the undistorted bank")
            sel,uv,z = project(native[ids],im.cam_from_world().matrix(),cam.params,[cam.width,cam.height])
            if len(sel)<3:
                continue
            name = im.name
            path = bank/"stereo/depth_maps"/(name+".photometric.bin")
            if not path.resolve().is_relative_to(bank.resolve()):
                raise ValueError("External map")
            depth = depth_map(path,basis["maps"][name][0])
            if depth.shape!=(cam.height,cam.width):
                raise ValueError("Resized depth map")
            w = weights(depth,uv,z,scale)
            row = np.zeros(len(points))
            row[ids[sel]] = w/np.maximum(1.,np.sqrt(z*scale))
            scores[name] = row
            if name not in tracks:
                tracks[name] = {p.point3D_id for p in im.get_observation_points2D()}
        chosen = choose(scores,tracks,budget)
        result[group] = dict(targets=len(points), eligible=len(scores), views=chosen,
                           scheduled_three=int(((np.stack([scores[n] for n in chosen])>0).sum(0)>=3).sum()))
    return result


def subset(source,out,names,factor):
    """Copy a registered single-image-per-frame model at a new image scale."""
    import pycolmap
    rec = pycolmap.Reconstruction(source)
    names = set(names)
    poses = {}
    for i in list(rec.reg_image_ids()):
        im = rec.images[i]
        if im.name in names:
            poses[im.name] = im.cam_from_world().matrix().copy()
        else:
            rec.deregister_frame(im.frame_id)
    if set(poses)!=names or not rec.is_valid() or rec.num_reg_images()!=len(names):
        raise ValueError("Check image names and single-image frames")
    for cam in rec.cameras.values():
        cam.rescale(factor)
    out.mkdir(parents=True)
    rec.write_binary(out)
    check = pycolmap.Reconstruction(out)
    for n,pose in poses.items():
        if not np.array_equal(check.find_image_with_name(n).cam_from_world().matrix(),pose):
            raise ValueError("Pose changed: "+n)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("trial","targets","output"):
        p.add_argument(k,type=Path)
    p.add_argument("--budget",type=int,default=40)
    from .storage import parse_paths
    a = parse_paths(p, writes="output")
    if a.output.exists():
        p.error("Choose a new selection file")
    transform = json.loads((a.trial/"merged/merge.json").read_bytes())["transform"]
    with np.load(a.targets,allow_pickle=False) as z:
        results = plan(a.trial/"bank",transform,z,a.budget)
    write(a.output,dict(groups=results,transform=transform,targets=sha(a.targets),
                        bank=sha(a.trial/"bank/bank.json"),code=sha(Path(__file__))))
    for k,v in results.items():
        print(k,len(v["views"]),v["scheduled_three"],"of",v["targets"])


if __name__=="__main__":
    main()

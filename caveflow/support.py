"""Check proposed surface points against fixed-pose COLMAP photometric depth maps."""
import argparse
import json
from pathlib import Path
import struct

import numpy as np

from .__main__ import sha
from .holdout import camera
from .selection import views


def intrinsics(path):
    result = {}
    with path.open("rb") as f:
        count, = struct.unpack("<Q", f.read(8))
        for _ in range(count):
            key, model, w, h = struct.unpack("<IIQQ", f.read(24))
            if model != 1 or key in result or not 0 < max(w, h) <= 16384 or min(w, h) == 0:
                raise ValueError("Use unique undistorted PINHOLE cameras")
            params = struct.unpack("<4d", f.read(32))
            if not np.isfinite(params).all() or min(params[:2]) <= 0:
                raise ValueError("Invalid camera calibration")
            result[key] = (w, h, *params)
        if not result or f.read(1):
            raise ValueError("Unexpected camera file length")
    return result


def depth_map(path, width, height):
    header = f"{width}&{height}&1&".encode("ascii")
    with path.open("rb") as f:
        if f.read(len(header)) != header:
            raise ValueError(f"Depth dimensions or channels changed at {path}")
        values = np.fromfile(f, "<f4", count=width*height)
        if values.size != width*height or f.read(1):
            raise ValueError(f"Wrong depth file length at {path}")
    return values.reshape(height, width)


def project(points, pose, calib, depth):
    """Return pixels, expected axial depth and signed residual in model units."""
    w, h, fx, fy, cx, cy = calib
    rot, centre = camera(pose)
    xyz = (points - centre) @ rot.T
    z = xyz[:, 2]
    uv = np.full((len(points), 2), np.nan)
    front = z > 0
    uv[front] = xyz[front, :2] / z[front, None] * [fx, fy] + [cx, cy]
    inside = front & (uv >= 0).all(axis=1) & (uv < [w, h]).all(axis=1)
    # COLMAP places pixel centres at half-integers. Do not interpolate across holes.
    x, y = np.floor(uv[inside]).astype(int).T
    value = depth[y, x]
    valid = np.isfinite(value) & (value > 0)
    error = np.full(len(points), np.nan)
    ids = np.flatnonzero(inside)[valid]
    error[ids] = value[valid] - z[ids]
    return uv, z, error


def evidence(points, centres, errors, tolerance, angle=8):
    """Require three agreeing maps and a matching ray pair separated by angle to 90 degrees."""
    if not np.isfinite(tolerance) or tolerance <= 0 or not 0 < angle < 90:
        raise ValueError("Use a positive tolerance and an angle between 0 and 90 degrees")
    if errors.shape != (len(centres), len(points)):
        raise ValueError("Mismatched observations")
    valid = np.isfinite(errors)
    hits = valid & (np.abs(errors) <= tolerance)
    best = np.zeros(len(points))
    for i in range(len(centres)):
        ids = np.flatnonzero(hits[i] & (hits[:i].sum(axis=0) > 0))
        if not len(ids):
            continue
        rays = centres[:i+1, None, :] - points[ids]
        norm = np.linalg.norm(rays, axis=2)
        rays /= np.maximum(norm[..., None], 1e-15)
        dot = np.einsum("ijk,jk->ij", rays[:-1], rays[-1])
        pairs = hits[:i, ids] & (dot >= 0) & (norm[:-1] > 0) & (norm[-1] > 0)
        spread = np.rad2deg(np.arccos(np.clip(np.where(pairs, dot, 1), 0, 1)))
        best[ids] = np.maximum(best[ids], spread.max(axis=0))
    return dict(valid=valid.sum(axis=0), agreeing=hits.sum(axis=0), angle=best,
                nearer=(valid & (errors < -tolerance)).sum(axis=0),
                farther=(valid & (errors > tolerance)).sum(axis=0),
                supported=(hits.sum(axis=0) >= 3) & (best >= angle))


def independent(training, check, excluded):
    if not training or not check or set(training) & set(check) or set(check) & set(excluded):
        raise ValueError("Repeated or missing views in the check")
    if set(training.values()) & set(check.values()) or len(set(check.values())) != len(check):
        raise ValueError("Repeated photo bytes in the check")


def check_frame(original, training, names, excluded):
    if not set(names) <= set(excluded) <= original.keys() or len(set(excluded)) != len(excluded):
        raise ValueError("Exclude the complete training set using unique registered names")
    if training.keys() != names.keys() or any(training[n][0] != original[n][0] for n in names):
        raise ValueError("Training views or poses differ from the parent registration")


def evaluate(model, run, points, edge, tolerance, angle):
    """Load a dense trial and verify the camera frame against the parent model."""
    folder = run/str(edge)
    receipt = json.loads((run/"run.json").read_bytes())
    if sha(folder/"fused.ply") != receipt["outputs"][str(edge)]["cloud"]:
        raise ValueError("Changed fusion output")
    original = views(model)
    current = views(folder/"sparse", with_camera=True)
    names = sorted(current)
    photos = json.loads((run/"inputs.json").read_bytes())["photos"]
    if set(photos) != set(names) or len(names) > 100:
        raise ValueError("Unexpected views in the dense run")
    if not (points.ndim == 2 and points.shape[1] == 3 and 0 < len(points) <= 10000
            and np.isfinite(points).all()):
        raise ValueError("Use 1 to 10000 finite XYZ points in the sparse frame")
    cameras = intrinsics(folder/"sparse/cameras.bin")
    centres, observations, hashes = [], [], {}
    for name in names:
        pose, _, cid = current[name]
        if name not in original or original[name][0] != pose or cid not in cameras:
            raise ValueError(f"Unmatched pose or camera at {name}")
        calib = cameras[cid]
        base = folder/"stereo/depth_maps"
        path = (base/(name+".photometric.bin")).resolve()
        if not path.is_relative_to(base.resolve()):
            raise ValueError("Unexpected depth path")
        image = depth_map(path, *calib[:2])
        hashes[name] = sha(path)
        observations.append(project(points, pose, calib, image))
        centres.append(camera(pose)[1])
    uv, z, errors = [np.stack(x) for x in zip(*observations)]
    centres = np.asarray(centres)
    result = evidence(points, centres, errors, tolerance, angle)
    result.update(points=points, cameras=np.asarray(names), centres=centres, uv=uv, z=z, errors=errors)
    return result, hashes


def run_check(args):
    out = args.output.resolve()
    if out.exists() or any(out.is_relative_to(p.resolve()) for p in (args.model, args.run, args.training)):
        raise ValueError("Choose a fresh local folder outside the source trees")
    excluded = args.exclude.read_text(encoding="utf-8-sig").splitlines()
    inputs = [json.loads((p/"inputs.json").read_bytes())["photos"] for p in (args.training, args.run)]
    independent(*inputs, excluded)
    train_sparse = args.training/str(args.edge)/"sparse"
    check_frame(views(args.model), views(train_sparse), inputs[0], excluded)
    if args.inventory:
        inventory = json.loads(args.inventory.read_bytes())["sha256"]
        if any(inventory.get(n) != h for group in inputs for n,h in group.items()):
            raise ValueError("Photo hash differs from inventory")
        independent({n:inventory[n] for n in excluded}, inputs[1], excluded)
    points = np.asarray(np.load(args.points, allow_pickle=False), dtype=float)
    result, hashes = evaluate(args.model, args.run, points, args.edge, args.tolerance, args.angle)
    summary = dict(points_sha256=sha(args.points), excluded_sha256=sha(args.exclude),
                   inventory_sha256=sha(args.inventory) if args.inventory else None,
                   training_poses=sha(train_sparse/"images.bin"),
                   check_cameras=sha(args.run/str(args.edge)/"sparse/cameras.bin"),
                   training_inputs=sha(args.training/"inputs.json"), check_inputs=sha(args.run/"inputs.json"),
                   model_images=sha(args.model/"images.bin"), depth_sha256=hashes,
                   edge=args.edge, tolerance=args.tolerance, minimum_angle=args.angle,
                   points=len(points), projected_into_three=int((result["valid"] >= 3).sum()),
                   supported=int(result["supported"].sum()),
                   scope="Photo-disjoint depth screening in a shared camera frame. No mesh changes.")
    out.mkdir(parents=True)
    np.savez_compressed(out/"observations.npz", **result)
    (out/"summary.json").write_text(json.dumps(summary, indent=2), encoding="utf8")
    print(f"{summary['supported']} of {len(points)} points have multi-view depth support")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("model", "training", "run", "exclude", "points", "output"):
        p.add_argument(name, type=Path)
    p.add_argument("--edge", type=int, default=960)
    p.add_argument("--inventory", type=Path, help="CaveFlow inventory of all excluded and check photos")
    p.add_argument("--tolerance", type=float, required=True, help="Maximum axial error in native model units")
    p.add_argument("--angle", type=float, default=8)
    try:
        from .storage import parse_paths
        run_check(parse_paths(p, writes="output"))
    except (OSError, ValueError, KeyError, struct.error) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()

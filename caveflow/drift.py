"""Image-only drift trials on a private in-memory copy of a COLMAP model."""
import argparse
import hashlib
from pathlib import Path

import numpy as np

from .__main__ import sha, write
from .blocks import trimmed_fit


def held_out(pid, seed=0):
    """Split entire point tracks, never individual observations."""
    key = f"{seed}:{pid}".encode("ascii")
    return int.from_bytes(hashlib.sha256(key).digest()[:4], "big") % 5 == 0


def support_mask(centres, counts, minimum=12):
    """Conservative camera screen for compact, single-component trials."""
    xyz = np.asarray(centres,float)
    count = np.asarray(counts)
    if (xyz.ndim != 2 or xyz.shape[1]!=3 or count.shape!=(len(xyz),) or
            not np.isfinite(xyz).all() or not np.isfinite(count).all() or minimum<4):
        raise ValueError("Check camera coordinates and track counts")
    radius = np.linalg.norm(xyz-np.median(xyz,axis=0),axis=1)
    return (count>=minimum) & (radius<=5*np.median(radius))


def grouped_ids(observations):
    """Group tracks sharing a rounded image pixel, including transitive ties."""
    parents, seen = {}, {}
    def find(k):
        while k!=parents[k]:
            parents[k]=parents[parents[k]]
            k=parents[k]
        return k
    for pid,image,x,y in observations:
        parents.setdefault(pid,pid)
        key=(image,round(x),round(y))
        other=seen.setdefault(key,pid)
        i,j=find(pid),find(other)
        parents[max(i,j)]=min(i,j)
    return {k:find(k) for k in parents}


def solve(rec, pc, variant, seed, steps, threads, direct=False):
    """Caller must supply a fresh reconstruction read from disk for each trial."""
    ids = sorted(rec.reg_image_ids())
    images = [rec.images[k] for k in ids]
    old = np.stack([im.projection_center() for im in images])
    counts = [im.num_points3D for im in images]
    valid = support_mask(old,counts)
    bad = {k for k,ok in zip(ids,valid) if not ok}
    excluded, test = [], []
    def observations():
        for pid,point in rec.points3D.items():
            for el in point.track.elements:
                yield pid, el.image_id, *rec.images[el.image_id].points2D[el.point2D_idx].xy
    group=grouped_ids(observations())
    for pid,point in rec.points3D.items():
        if any(el.image_id in bad for el in point.track.elements):
            excluded.append(pid)
        elif held_out(group[pid],seed):
            test.append(pid)
    # Remove from this transient trial only. Keep the source model intact.
    for pid in excluded+test:
        rec.delete_point3D(pid)
    train = np.array([im.num_points3D for im in images])
    if valid.sum()<5 or not test or np.min(train[valid])<4:
        raise ValueError("Insufficient train/test support")
    config = pc.BundleAdjustmentConfig()
    for k,ok in zip(ids,valid):
        if ok:
            config.add_image(k)
    config.fix_gauge(pc.BundleAdjustmentGauge.TWO_CAMS_FROM_WORLD)
    if variant=="opencv":
        for camera in rec.cameras.values():
            if camera.model_name!="RADIAL":
                raise ValueError("The opencv conversion expects RADIAL inputs")
            f,cx,cy,k1,k2 = camera.params
            camera.model = pc.CameraModelId.OPENCV
            camera.params = np.array([f,f,cx,cy,k1,k2,0.,0.])
    opt = pc.BundleAdjustmentOptions()
    opt.refine_focal_length = opt.refine_extra_params = variant!="fixed"
    opt.refine_principal_point = variant=="opencv"
    opt.ceres.loss_function_type = pc.LossFunctionType.HUBER
    opt.ceres.loss_function_scale = 3.
    opt.ceres.use_gpu = False
    if direct:
        # Iterative Schur can leave slow, scene-wide scale modes nearly untouched.
        opt.ceres.max_num_images_direct_sparse_cpu_solver = max(
            opt.ceres.max_num_images_direct_sparse_cpu_solver,len(ids)+1)
        opt.ceres.solver_options.initial_trust_region_radius = 1e7
    opt.ceres.solver_options.num_threads = threads
    opt.ceres.solver_options.max_num_iterations = steps
    opt.ceres.solver_options.function_tolerance = 1e-7
    opt.print_summary = False
    solver = pc.create_default_bundle_adjuster(opt,config,rec)
    result = solver.solve()
    print(result.brief_report(),flush=True)
    if not result.is_solution_usable():
        raise ValueError("Unusable solution")
    new = np.stack([im.projection_center() for im in images])
    # Restore a common frame for comparison. Do not splice excluded poses back in.
    mat,offset,_ = trimmed_fit(new[valid],old[valid])
    scale = np.linalg.norm(mat[0])
    rot = mat.T / scale
    poses = {}
    for j,im in enumerate(images):
        row = dict(camera=im.camera_id,original=int(counts[j]),training=int(train[j]))
        if valid[j]:
            row.update(centre=(new[j]@mat+offset).tolist(),
                       world_to_camera=(im.cam_from_world().rotation.matrix()@rot.T).tolist())
        poses[im.name] = row
    cameras = {k:dict(model=v.model_name,params=v.params.tolist()) for k,v in rec.cameras.items()}
    return dict(poses=poses,cameras=cameras,held_out=sorted(test),excluded=sorted(excluded),
                groups=len(set(group.values())),held_out_groups=len({group[k] for k in test}),
                termination=result.termination_type.name,
                fit_tracks=rec.num_points3D(),summary=result.brief_report(),
                return_to_original=dict(matrix=mat.tolist(),offset=offset.tolist()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--variant",choices=["fixed","native","opencv"],default="fixed")
    parser.add_argument("--seed",type=int,default=0)
    parser.add_argument("--steps",type=int,default=25)
    parser.add_argument("--threads",type=int,default=3)
    parser.add_argument("--direct",action="store_true",help="Use direct Schur for long weakly connected sequences (extra RAM)")
    parser.add_argument("--export",action="store_true",help="Save a separate training-only COLMAP component")
    from .storage import parse_paths
    args = parse_paths(parser, writes="output")
    try:
        import pycolmap as pc
        fingerprint=sha(Path(__file__))
        source,out = args.model.resolve(),args.output.resolve()
        if out.exists() or out.is_relative_to(source) or not 1<=args.steps<=200 or not 1<=args.threads<=32:
            raise ValueError("Use a new external folder, 1–200 iterations and 1–32 threads")
        def files():
            return {p.name:sha(p) for p in sorted(source.glob("*.bin"))}
        before = files()
        if not {"cameras.bin","images.bin","points3D.bin"} <= before.keys():
            raise ValueError("Expected a COLMAP binary model")
        rec = pc.Reconstruction(source)
        if any(r.num_sensors()>1 for r in rec.rigs.values()):
            raise ValueError("Requires a single sensor per rig")
        data = solve(rec,pc,args.variant,args.seed,args.steps,args.threads,args.direct)
        if before!=files() or fingerprint!=sha(Path(__file__)):
            raise ValueError("Source or code changed")
        out.mkdir(parents=True)
        write(out/"candidate.json",data)
        exported={}
        if args.export:
            tf=data["return_to_original"]
            for im in list(rec.images.values()):
                if im.has_pose and "centre" not in data["poses"][im.name]:
                    rec.deregister_frame(im.frame_id)
            rec.transform(pc.Sim3d(np.column_stack([np.array(tf["matrix"]).T,tf["offset"]])))
            rec.update_point_3d_errors()
            dest=out/"training"
            dest.mkdir()
            rec.write_binary(dest)
            exported={p.name:sha(p) for p in dest.iterdir()}
        write(out/"run.json",dict(status="DIAGNOSTIC ONLY",source=before,pycolmap=pc.__version__,
            export=exported,
            arguments={k:str(v) for k,v in vars(args).items()},module=sha(Path(__file__)),
            candidate=sha(out/"candidate.json")))
    except (ValueError,RuntimeError,OSError,ImportError) as e:
        parser.error(str(e))


if __name__=="__main__":
    main()

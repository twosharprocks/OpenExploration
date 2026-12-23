"""Recover coverage along measured surface boundaries without camera adjustment."""
from pathlib import Path
import argparse
import shutil
import subprocess
import sys
import numpy as np
from .__main__ import sha, write
from .depth_bank import command
from .recovery import plan, subset
from .recovery_mesh import read, get_mesh, owner, verify_poses
from .recovery_rim import recover
from .recovery_pool import pool
from .coverage_stop import remaining


def rim_targets(trial, groups):
    """Use rejected faces only to aim the search. No reference mesh needed."""
    v,_,f = get_mesh(trial/"model/candidate.ply")
    keep = np.load(trial/"model/keep.npy",allow_pickle=False)
    if keep.dtype!=bool or keep.shape!=(len(f),):
        raise ValueError("Incorrect screening mask")
    p = v[f[~keep]].mean(1)
    labels = owner(trial)(p)
    result = {}
    for name in groups:
        q = p[labels==name]
        if not len(q):
            raise ValueError("No matching search area: "+name)
        _,indices = np.unique(np.floor(q/.12),axis=0,return_index=True)
        result[name] = q[indices]
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("trial","registered","photos","work"):
        p.add_argument(k,type=Path)
    targets=p.add_mutually_exclusive_group(required=True)
    targets.add_argument("--sections",nargs="+")
    targets.add_argument("--targets",type=Path)
    p.add_argument("--factor",type=float,default=1.)
    p.add_argument("--budget",type=int,default=40)
    p.add_argument("--edge",type=int,default=1600)
    p.add_argument("--colmap",default="colmap")
    p.add_argument("--reserve-gib",type=float,default=50)
    p.add_argument("--run",action="store_true")
    p.add_argument("--previous-decision",type=Path,help="Skip stopped sections on follow-up runs")
    from .storage import child_flags, parse_paths
    a, storage=parse_paths(p, raw="photos", writes="work", with_layout=True)
    trial,registered,photos,work=[q.resolve() for q in (a.trial,a.registered,a.photos,a.work)]
    if work.exists() or any(work.is_relative_to(q) for q in (trial,registered,photos)):
        p.error("Use a new directory outside all inputs")
    if not (320<=a.edge<=4096 and 0<a.factor<=16 and 4<=a.budget<=500 and a.reserve_gib>=0):
        p.error("Invalid edge length, photo factor, budget or reserve")
    names=a.sections
    if a.targets:
        with np.load(a.targets,allow_pickle=False) as z:
            names=z.files
    if a.previous_decision:
        previous=read(a.previous_decision)
        if previous.get("bank")!=sha(trial/"bank/bank.json"):
            p.error("Decision does not match this camera and depth bank")
        try:
            names=remaining(names,previous)
        except ValueError as error:
            p.error(str(error))
        if not names:
            print("All requested sections stopped. No further refinement.")
            return
    if a.targets:
        with np.load(a.targets,allow_pickle=False) as z:
            points={name:z[name] for name in names}
    else:
        points=rim_targets(trial,names)
    frame=read(trial/"merged/merge.json")["transform"]
    bank=trial/"bank"
    groups=plan(bank,frame,points,a.budget)
    names=sorted({n for g in groups.values() for n in g["views"]})
    required=6+len(names)*a.edge**2*36/2**30
    print(len(names),"selected photos. Allow",round(required,2),"GiB plus reserve.")
    if not a.run:
        for n in names:
            print(n)
        return
    import pycolmap
    from PIL import Image
    exe=shutil.which(a.colmap)
    if not exe or shutil.disk_usage(next(q for q in work.parents if q.exists())).free/2**30<required+a.reserve_gib:
        p.error("Check COLMAP and local free space")
    source=pycolmap.Reconstruction(registered)
    original=pycolmap.Reconstruction(bank/"sparse")
    for n in names:
        path=photos/n
        if not path.resolve().is_relative_to(photos) or not path.is_file():
            p.error("Missing or external photo "+n)
        im=source.find_image_with_name(n)
        if im is None or not np.allclose(im.cam_from_world().matrix(),
                original.find_image_with_name(n).cam_from_world().matrix(),rtol=0,atol=1e-10):
            p.error("Unregistered or changed camera "+n)
        with Image.open(path) as img:
            if img.size!=(round(im.camera.width*a.factor),round(im.camera.height*a.factor)):
                p.error("Check scale of photo "+n)
    work.mkdir(parents=True)
    np.savez(work/"targets.npz",**points)
    selection=dict(groups=groups,transform=frame,targets=sha(work/"targets.npz"),
                   bank=sha(bank/"bank.json"),code=sha(Path(__file__)))
    if a.previous_decision:
        selection["previous_decision"]=sha(a.previous_decision)
    write(work/"views.json",selection)
    subset(registered,work/"native",names,a.factor)
    subprocess.run([sys.executable,"-B","-m","caveflow.depth_bank",str(work/"native"),
        str(photos),str(work/"high"),"--edge",str(a.edge),"--colmap",exe,
        "--reserve-gib",str(a.reserve_gib+4),"--run",*child_flags(storage)],check=True)
    verify_poses(trial,work,selection)
    command(exe,work/"fusion.log",a.reserve_gib,"stereo_fusion",
            workspace_path=work/"high",input_type="photometric",output_path=work/"fused.ply",
            **{"StereoFusion.min_num_pixels":3,"StereoFusion.num_threads":4})
    recover(trial,work,work/"direct")
    pool(trial,work,work/"direct",work/"pooled")


if __name__=="__main__":
    main()

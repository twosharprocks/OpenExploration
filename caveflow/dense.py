"""Controlled, local COLMAP resolution trials on registered views."""
import argparse
from pathlib import Path
import json
import shutil
import subprocess
import sys
import time

from .__main__ import sha, write
from . import __version__
from .selection import views, neighbours


def plan(images, model, selected, edges, floor, free):
    if not 5 <= len(selected) <= 100 or len(selected)!=len(set(selected)):
        raise ValueError("Choose 5-100 distinct registered views")
    if not edges or len(set(edges)) != len(edges) or any(not 320<=n<=4096 for n in edges):
        raise ValueError("Supply unique edges in 320-4096 pixels")
    # Reserve space for four float channels, images, fusion, mesh and temporary spill.
    budget = len(selected)*sum(n*n for n in edges)*32 + 512*1024**2
    if not 0<=floor<=100000 or free<budget+floor*1024**3:
        raise ValueError("Insufficient space for pilot and requested free-space reserve")
    for name in selected:
        path=(images/name).resolve()
        if name not in model or not path.is_relative_to(images) or not path.is_file():
            raise ValueError(f"Unregistered or missing photo {name}")
    return budget


def trial(args, storage=None, progress=None):
    source, images, out = (p.resolve() for p in (args.model,args.images,args.output))
    if out.exists() or out.is_relative_to(images) or out.is_relative_to(source):
        raise ValueError("Give a fresh destination outside the model and photo folders")
    exe = shutil.which(args.colmap)
    if not exe:
        raise ValueError("Provide the COLMAP 4.2 executable")
    model = views(source)
    names = (args.selection.read_text(encoding="utf-8-sig").splitlines() if args.selection
             else neighbours(model,args.anchor,args.count))
    parent = next(p for p in out.parents if p.exists())
    budget = plan(images,model,names,args.edges,args.reserve_gib,shutil.disk_usage(parent).free)
    names.sort()
    if not progress:
        print(f"Selected {len(names)} images. Estimated allowance {budget/2**30:.2f} GiB",flush=True)
    if not args.run:
        print(*names,sep="\n")
        return
    inputs = {n:sha(images/n) for n in names}
    models = {k.name:sha(k) for k in source.glob("*.bin")}
    env = storage.scratch_env(out.relative_to(storage.working)) if storage else None
    out.mkdir(parents=True)
    timings=[]
    flags=getattr(subprocess,"CREATE_NO_WINDOW",0)
    def call(stage,cmd,**options):
        if progress:
            progress(cmd)
        argv=[exe,cmd,"--log_target","stderr"]
        for k,v in options.items():
            argv.extend(["--"+k,str(v)])
        before=time.monotonic()
        with (out/(stage+".log")).open("xb") as log:
            ret=subprocess.run(argv,stdout=log,stderr=subprocess.STDOUT,env=env,creationflags=flags)
        elapsed=time.monotonic()-before
        free=shutil.disk_usage(out).free
        info=dict(stage=stage,seconds=elapsed,command=argv,exit=ret.returncode,free=free)
        timings.append(info)
        with (out/"steps.jsonl").open("a",encoding="utf8") as f:
            print(json.dumps(info),file=f)
        if not progress:
            print(stage,ret.returncode,round(elapsed,2),round(free/2**30,2),"GiB free",flush=True)
        if free<args.reserve_gib*2**30:
            raise ValueError("Free-space reserve reached")
        if ret.returncode:
            raise ValueError(f"{stage} failed. Inspect its log.")
    version=subprocess.check_output([exe,"help"],stderr=subprocess.STDOUT,env=env,
                                    creationflags=flags).decode(errors="replace").splitlines()[0]
    write(out/"inputs.json",dict(caveflow=__version__,photos=inputs,model=models,edges=args.edges,budget=budget,
                                 colmap=version,reserve_gib=args.reserve_gib))
    exclude=sorted(set(model)-set(names))
    subset=source
    if exclude:
        subset=out/"subset"
        subset.mkdir()
        (out/"exclude.txt").write_text("\n".join(exclude)+"\n",encoding="utf8")
        call("subset","image_deleter",input_path=source,output_path=subset,image_names_path=out/"exclude.txt")
    def check(folder):
        current=views(folder)
        if sorted(current)!=names or any(model[n][0]!=current[n][0] for n in names):
            raise ValueError("Image membership or pose changed")
    check(subset)
    results={}
    pairlist=None
    for size in args.edges:
        tag=str(size)
        target=out/tag
        target.mkdir()
        call(tag+"-undistort","image_undistorter",image_path=images,input_path=subset,
             output_path=target,max_image_size=size,num_threads=4,num_patch_match_src_images=7)
        check(target/"sparse")
        cfg=(target/"stereo/patch-match.cfg").read_text().splitlines()
        if sorted(cfg[::2])!=names:
            raise ValueError("Stereo image set changed")
        pairs=dict(zip(cfg[::2],cfg[1::2],strict=True))
        if pairlist is not None and pairs!=pairlist:
            raise ValueError("Stereo source settings changed")
        pairlist=pairs
        call(tag+"-stereo","patch_match_stereo",workspace_path=target,**{
            "PatchMatchStereo.gpu_index":0,"PatchMatchStereo.window_radius":4,
            "PatchMatchStereo.window_step":2,"PatchMatchStereo.num_samples":8,
            "PatchMatchStereo.num_iterations":3,"PatchMatchStereo.cache_size":5,
            "PatchMatchStereo.geom_consistency":0})
        missing=[n for n in names if not (target/"stereo/depth_maps"/(n+".photometric.bin")).is_file()]
        if missing:
            raise ValueError(f"Missing depth maps {missing}. Preserve this failed trial.")
        call(tag+"-fuse","stereo_fusion",workspace_path=target,input_type="photometric",
             output_path=target/"fused.ply",**{"StereoFusion.min_num_pixels":3,"StereoFusion.num_threads":4})
        call(tag+"-mesh","poisson_mesher",input_path=target/"fused.ply",output_path=target/"mesh.ply",
             **{"PoissonMeshing.depth":10,"PoissonMeshing.trim":7,"PoissonMeshing.num_threads":4})
        results[tag]=dict(mesh=sha(target/"mesh.ply"),cloud=sha(target/"fused.ply"),
                          bytes=sum(k.stat().st_size for k in target.rglob("*") if k.is_file()))
    if inputs!={n:sha(images/n) for n in names} or models!={k.name:sha(k) for k in source.glob("*.bin")}:
        raise ValueError("Source changed during processing")
    write(out/"run.json",dict(status="EXPERIMENTAL - inspect inferred faces and scale",
                               outputs=results,steps=timings,stereo=pairlist))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model",type=Path)
    parser.add_argument("images",type=Path)
    parser.add_argument("output",type=Path)
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--selection",type=Path)
    group.add_argument("--anchor")
    parser.add_argument("--count",type=int,default=24)
    parser.add_argument("--edges",type=int,nargs="+",default=[960,2048])
    parser.add_argument("--colmap",default="colmap")
    parser.add_argument("--reserve-gib",type=float,required=True)
    parser.add_argument("--run",action="store_true")
    try:
        from .storage import parse_paths
        trial(*parse_paths(parser, raw="images", writes="output", with_layout=True))
    except (ValueError,OSError,subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__=="__main__":
    sys.exit(main())

"""Local, write-once pilot runs. The caller chooses each new destination."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import platform
import shutil
import stat
import subprocess
import sys

from . import __version__
from .storage import Storage, configure


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write(path, record):
    with path.open("x", encoding="utf8") as f:
        json.dump(record, f, indent=2, allow_nan=False)


def _link(path):
    # Python 3.11 does not yet expose Path.is_junction on Windows.
    return path.is_symlink() or (
        sys.platform == "win32" and
        getattr(path.lstat(), "st_reparse_tag", 0) == stat.IO_REPARSE_TAG_MOUNT_POINT
    )


def inventory(root):
    if not root.is_dir():
        raise ValueError("Expected a source directory")
    if _link(root):
        raise ValueError("Inventory the link target separately")
    # Windows TEMP can use a short name (e.g. RUNNER~1). Resolve that
    # spelling once before comparing each entry with its absolute path.
    root = root.resolve(strict=True)
    hashes = {}
    def visit(folder):
        for p in sorted(folder.iterdir()):
            if _link(p) or p.resolve()!=p.absolute():
                raise ValueError(f"Remove links from selection or inventory their target separately {p}")
            if p.is_dir():
                visit(p)
            elif p.is_file():
                before = p.stat()
                digest = sha(p)
                after = p.stat()
                if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):
                    raise ValueError(f"Source changed while reading {p}")
                hashes[p.relative_to(root).as_posix()] = digest
            else:
                raise ValueError(f"Unsupported file {p}")
    visit(root)
    if not hashes:
        raise ValueError("Empty selection")
    return hashes


def sparse(args, root, out, meta, storage=None, progress=None):
    from PIL import Image
    from .survey import number
    exe = shutil.which(args.colmap)
    if not exe:
        raise ValueError("Supply an installed COLMAP executable via --colmap")
    images = inventory(root)
    if not 5 <= len(images) <= 200 or any(Path(k).suffix.lower() not in
                                          (".jpg",".jpeg",".png") for k in images):
        raise ValueError("Select 5 to 200 JPEG or PNG perspective photos only")
    if len(set(images.values())) != len(images):
        raise ValueError("Duplicate photo bytes. Select unique exposures.")
    sizes = set()
    for key in images:
        with Image.open(root/key) as im:
            sizes.add(im.size)
            if im.getexif().get(274, 1) != 1:
                raise ValueError("Normalise EXIF rotation and calibration on a working copy")
    if len(sizes) != 1:
        raise ValueError("Split mixed image dimensions before sharing a camera")
    meta.update(images=images, commands=[])
    if args.params:
        numbers = [number(x) for x in args.params.split(",")]
        if len(numbers)!={"SIMPLE_RADIAL":4,"PINHOLE":4,"OPENCV":8,"OPENCV_FISHEYE":8}[args.camera]:
            raise ValueError("Check camera parameter count")
    if args.camera in ("OPENCV_FISHEYE","PINHOLE") and not args.params:
        raise ValueError("Supply calibrated camera parameters")
    work, env = out, None
    if storage:
        run = out.relative_to(storage.output)
        work = storage.write(run, "working")
        scratch = storage.write(Path("colmap") / run, "cache")
        if work.exists() or scratch.exists():
            raise ValueError("Choose a fresh name for the working and cache directories")
        if any(p.is_relative_to(root) for p in (scratch, work)):
            raise ValueError("Keep COLMAP working files outside the image selection")
        env = storage.scratch_env(run)
        work.mkdir(parents=True)
        meta.update(workspace=str(work), scratch=str(scratch))
    out.mkdir(parents=True)
    db, models = work/"features.db", work/"models"
    models.mkdir()
    shared = ["--database_path",db]
    camera = ["--ImageReader.camera_model",args.camera,"--ImageReader.single_camera",1]
    fixed = []
    if args.params:
        camera += ["--ImageReader.camera_params",args.params]
        fixed = ["--Mapper.ba_refine_focal_length",0,"--Mapper.ba_refine_principal_point",0,
                 "--Mapper.ba_refine_extra_params",0]
    def run(*options):
        if progress:
            progress(options[0])
        cmd = [exe,*map(str,options)]
        if options[0] != "help" and supports_target:
            cmd += ["--log_target","stderr"]
        meta["commands"].append(cmd)
        with (work/"colmap.log").open("ab") as log:
            log.write((" ".join(cmd)+"\n").encode())
            log.flush()
            subprocess.run(cmd,check=True,stdout=log,stderr=subprocess.STDOUT,env=env,
                           creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    supports_target = "--log_target" in subprocess.run(
        [exe,"feature_extractor","-h"],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
        encoding="utf8",errors="replace",check=True,env=env,
        creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)).stdout
    run("help")
    run("feature_extractor",*shared,"--image_path",root,*camera,
        "--FeatureExtraction.use_gpu",0,"--FeatureExtraction.num_threads",args.threads)
    run("exhaustive_matcher",*shared,"--FeatureMatching.use_gpu",0,
        "--FeatureMatching.num_threads",args.threads)
    run("mapper",*shared,"--image_path",root,"--output_path",models,
        "--Mapper.num_threads",args.threads,*fixed)
    results = {}
    for folder in sorted(models.iterdir()):
        if not folder.is_dir():
            continue
        dest = out/(folder.name+".ply")
        run("model_converter","--input_path",folder,"--output_path",dest,"--output_type","PLY")
        run("model_analyzer","--path",folder)
        results[dest.name] = sha(dest)
    if not results or images != inventory(root):
        raise ValueError("No sparse component or changed photos. Inspect colmap.log")
    meta.update(components=results, status="UNSCALED - REVIEW EACH COMPONENT")
    write(out/"run.json",meta)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="caveflow",
        description="Build and check cave models and maps locally. Try 'caveflow demo my-first-run'.")
    parser.add_argument("--version", action="version", version=f"CaveFlow {__version__}")
    configure(parser)
    sub = parser.add_subparsers(dest="task",required=True)
    from . import setup_cli
    setup_cli.configure(sub)
    demo = sub.add_parser("demo", help="Create two synthetic maps and 3D models offline")
    demo.add_argument("output", type=Path, help="New directory for both examples")
    paths = sub.add_parser("paths", help="Preview the storage profile without writing files")
    paths.add_argument("--check", action="store_true", help="Check source, drives and free space")
    try:
        import numpy as np
        import PIL
        import reportlab
        from .model import glb, read_ply
        from .sheet import sheet, entrance_label
        from .survey import solve, register, number
        from . import tags
    except (ImportError, OSError, ValueError, RuntimeError) as error:
        missing = str(error)
        number = float
        sub.add_parser("tags")
    else:
        missing = None
        tags.configure(sub)
    for task in ("inventory","verify","sparse","survey","surface","spans","maps","viewer","design"):
        p = sub.add_parser(task)
        p.add_argument("source",type=Path)
        p.add_argument("output",type=Path,help="new directory, or manifest file for inventory/verify")
        if task=="viewer":
            p.add_argument("--title",default="Cave model")
        if task=="design":
            p.add_argument("--recipe",type=Path,required=True)
            p.add_argument("--metres-z-up-north",action="store_true",required=True)
        if task=="spans":
            p.add_argument("--checks", type=Path, required=True, help="Separate measured span CSV")
            p.add_argument("--limit", type=number, required=True, help="Absolute distance limit in metres")
            p.add_argument("--angle-limit", type=number, help="Absolute bearing limit in degrees")
            p.add_argument("--north", choices=["+Y","grid","true","magnetic"],
                           help="Common bearing reference for the checks and the model")
        if task=="sparse":
            p.add_argument("--colmap",default="colmap")
            p.add_argument("--camera",choices=["SIMPLE_RADIAL","OPENCV","PINHOLE","OPENCV_FISHEYE"],
                           default="SIMPLE_RADIAL")
            p.add_argument("--params",help="one fixed COLMAP intrinsic vector, comma separated")
            p.add_argument("--threads",type=int,default=2,choices=range(1,33))
        if task in ("survey","surface"):
            p.add_argument("--title",default="Survey review")
            p.add_argument("--entrance-gps",type=Path,help="Print approximate physical entrance coordinates from a WGS84 JSON file")
            p.add_argument("--north",choices=["+Y","grid","true","magnetic"],default="+Y")
            p.add_argument("--limit",type=number,help="predeclared review tolerance in metres")
        if task=="survey":
            p.add_argument("--aliases",type=Path,help="reviewed endpoint substitutions CSV")
        if task=="surface":
            p.add_argument("--editions",type=Path,help="Also render the A2 editions specified by a map recipe")
            group = p.add_mutually_exclusive_group(required=True)
            group.add_argument("--metres-z-up",action="store_true",help="already metric, Z up")
            group.add_argument("--controls",type=Path)
            p.add_argument("--solve-scale",action="store_true",help="for unscaled data only")
    args = parser.parse_args(argv)
    try:
        profile = vars(args).pop("config")
        storage = Storage.load(profile) if profile is not None else None
        if args.task in setup_cli.COMMANDS:
            return setup_cli.run(args, storage)
        if args.task == "paths":
            if not storage:
                parser.error("Specify --config FILE or set CAVEFLOW_CONFIG")
            storage.show(args.check)
            return 0
        if missing:
            parser.error(f"Check core dependencies with caveflow doctor. {missing}")
        if storage:
            storage = storage.checked()
            for key, value in vars(args).items():
                if isinstance(value, Path):
                    setattr(args, key, storage.write(value) if key == "output" else storage.read(value))
        out = args.output.resolve()
        src = getattr(args, "source", None)
        if src is not None:
            if args.task in ("inventory", "verify", "sparse") and _link(src):
                raise ValueError("Select the link target separately")
            src = src.resolve()
        if src is not None and (out == src or src in out.parents):
            raise ValueError("Keep outputs outside the input selection")
        if args.task!="verify" and out.exists():
            raise ValueError("Destination exists. Give this attempt a new name.")
        if args.task=="demo":
            from .demo import build
            from .storage import child_flags
            return build(out, main, child_flags(storage))
        if args.task in ("viewer","design"):
            from . import preview
            from .storage import _local
            _local(out)
            if src.suffix.lower() not in (".ply",".glb"):
                raise ValueError("Select a PLY or CaveFlow GLB")
            scene=preview.load(("Model","file",src,None))
            if args.task=="viewer":
                from . import web_view
                web_view.export(scene,out,args.title)
            else:
                from . import design
                design.publish(scene,design.read(scene,args.recipe),out,confirmed=args.metres_z_up_north)
            print(out)
            return 0
        if args.task in ("inventory","verify"):
            files = inventory(src)
            if args.task=="inventory":
                if storage:
                    out.parent.mkdir(exist_ok=True, parents=True)
                write(out, dict(sha256=files))
            else:
                original = json.loads(out.read_text(encoding="utf8"))["sha256"]
                changed = sorted(k for k in files.keys() | original.keys() if files.get(k)!=original.get(k))
                if changed:
                    raise ValueError(f"Missing, new or changed files {changed}")
            print(len(files),"files",args.task)
            return 0
        meta = dict(version=__version__, python=platform.python_version(), numpy=np.__version__,
                    pillow=PIL.__version__, reportlab=reportlab.Version,
                    parameters={k:str(v) for k,v in vars(args).items()})
        if storage:
            meta["storage"] = storage.describe()
        if args.task=="tags":
            status = tags.run(args, out, meta)
            meta.update(outputs=inventory(out))
            write(out/"run.json", meta)
            print(out, meta["status"])
            return status
        if args.task=="sparse":
            sparse(args,src,out,meta,storage)
            print(meta["status"],list(meta["components"]))
            return 0
        meta["sha256"] = sha(src)
        if args.task=="maps":
            from .editions import render
            out.mkdir(parents=True)
            meta["editions"] = render(src,out)
            meta.update(outputs=inventory(out))
            write(out/"run.json",meta)
            print(out,*meta["editions"]["files"])
            return 0
        if args.task=="spans":
            from .spans import check, save_table
            digest = sha(args.checks)
            result, groups, info = check(src, args.checks, args.limit, args.angle_limit, args.north)
            if digest != sha(args.checks) or meta["sha256"] != sha(src):
                raise ValueError("Inputs changed during span check")
            out.mkdir(parents=True)
            save_table(out/"residuals.csv", result)
            save_table(out/"groups.csv", groups)
            meta.update(info, checks_sha256=digest, outputs=inventory(out))
            write(out/"run.json", meta)
            print(out, info["status"], info["flagged"], "of", info["spans"], "flagged")
            return 2 if info["flagged"] else 0
        entrance = ""
        if args.entrance_gps:
            raw_fix = args.entrance_gps.read_bytes()
            entrance = entrance_label(json.loads(raw_fix))
            meta["entrance_sha256"] = hashlib.sha256(raw_fix).hexdigest()
            meta["entrance_label"] = entrance
        names = None
        if args.task=="survey":
            if args.limit is None:
                raise ValueError("Specify --limit in metres for raw loops and adjusted legs")
            if args.aliases:
                meta["aliases_sha256"] = sha(args.aliases)
            xyz, idx, names, info = solve(src,args.limit,args.aliases)
            if args.aliases and sha(args.aliases)!=meta["aliases_sha256"]:
                raise ValueError("Changed alias file")
            rgb = np.tile(np.array([112,221,193],"u1"),(len(xyz),1))
            kind, mode = "Survey centreline", 1
        else:
            if args.controls:
                if args.limit is None:
                    raise ValueError("Declare a control limit")
                meta["controls_sha256"] = sha(args.controls)
            elif args.solve_scale or args.limit is not None:
                raise ValueError("Scale solving and tolerance require controls")
            xyz,rgb,idx = read_ply(src)
            info = dict(status="USER FRAME")
            if args.controls:
                xyz, check = register(xyz,args.controls,args.limit,args.solve_scale)
                if sha(args.controls)!=meta["controls_sha256"]:
                    raise ValueError("Changed controls")
                info.update(status="CONTROL SCREEN PASSED",registration=check)
            kind,mode = ("Point cloud",0) if idx is None else ("Triangle mesh",4)
            if rgb is None:
                rgb = np.tile(np.array([95,168,160],"u1"),(len(xyz),1))
                kind += "  /  plain symbol"
            else:
                kind += "  /  source RGB"
        if meta["sha256"]!=sha(src):
            raise ValueError("Changed input")
        out.mkdir(parents=True)
        if names:
            with (out/"stations.csv").open("x",encoding="utf8",newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["station","x_m","y_m","z_m"])
                writer.writerows([name,*pt] for name,pt in zip(names,xyz))
        glb(out/"model.glb",xyz,rgb,idx,mode)
        north = "+Y" if args.north=="+Y" else args.north.upper()+" N"
        result = sheet(out/"map.pdf",args.title,xyz,rgb,idx,names,info["status"],kind,north,entrance)
        if args.task=="surface" and args.editions:
            from .editions import render
            meta["editions"] = render(args.editions,out,(xyz,rgb,idx))
        meta.update(info,**result,kind=kind,vertices=len(xyz),glb_axes="X,Z,-Y in metres",
                    outputs=inventory(out))
        write(out/"run.json",meta)
        print(out,info["status"])
        return 2 if info["status"]=="REVIEW" else 0
    except (OSError,ValueError,KeyError,RuntimeError,subprocess.CalledProcessError) as e:
        parser.error(str(e))


if __name__=="__main__":
    sys.exit(main())

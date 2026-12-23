"""Opt-in reconstruction stages for a saved project. Scientific imports stay lazy."""
from argparse import Namespace
import json
import math
from pathlib import Path
import shutil
import struct

from . import doctor, __version__
from .__main__ import inventory, sha, sparse, write

CAMERAS = {"SIMPLE_RADIAL":4, "PINHOLE":4, "OPENCV":8, "OPENCV_FISHEYE":8}
MODES = ("off", "sparse", "dense")
DEFAULT = dict(raven=False, photos="off", camera="SIMPLE_RADIAL", params="", reserve_gib=50)
RAVEN = [
    ("decode","Decode laser and IMU"),
    ("forward","Track Raven forwards"),
    ("reverse","Track Raven backwards"),
    ("audit","Compare tracks and filter returns"),
    ("preview","Local Raven model and map"),
]
HINTS = {
    "decode":"Read one indexed sensor bag. Save the source hash, laser sweeps and motion samples.",
    "forward":"Estimate the local trajectory from laser returns and gyro measurements.",
    "reverse":"Run an independent reverse tracking pass with alternate sampling.",
    "audit":"Check drift and held-out points. Keep only returns supported at another time.",
    "preview":"Export an isolated metric review. Check tracking before any registration.",
    "sparse":"Match underwater photos with COLMAP on CPU. Each component has its own unknown scale.",
    "dense":"GPU pilot at 480 px. Inspect sparse alignment first. Resume only if the poses look sound.",
}
ROLES = dict(decode="cache", forward="working", reverse="working", audit="working",
             sparse="working", dense="working")
GIB = 2**30


def settings(value=None):
    if value is None:
        value = {}
    if not isinstance(value,dict) or set(value)-set(DEFAULT):
        raise ValueError("Check reconstruction settings")
    cfg=DEFAULT | value
    if type(cfg["raven"]) is not bool or cfg["photos"] not in MODES:
        raise ValueError("Choose a reconstruction mode")
    floor=float(cfg["reserve_gib"])
    if not 0<=floor<=100000:
        raise ValueError("Enter a non-negative free space reserve in GiB")
    cfg["reserve_gib"]=floor
    camera, params=cfg["camera"],cfg["params"]
    if camera not in CAMERAS or not isinstance(params,str):
        raise ValueError("Check the camera model and calibration")
    if cfg["photos"]=="off":
        cfg.update(camera=DEFAULT["camera"],params="")
    elif params.strip():
        numbers=[float(v) for v in params.split(",")]
        if (len(numbers)!=CAMERAS[camera] or not all(map(math.isfinite,numbers))
                or min(numbers[:1 if camera=="SIMPLE_RADIAL" else 2])<=0):
            raise ValueError(f"Expected {CAMERAS[camera]} finite camera parameters and positive focal lengths")
        cfg["params"]=",".join(map(str,numbers))
    elif camera in ("PINHOLE","OPENCV_FISHEYE"):
        raise ValueError("Enter calibrated lens parameters")
    else:
        cfg["params"]=""
    return cfg


def stages(info, checks, cfg):
    jobs=[]
    if cfg["raven"]:
        from .bag_index import inspect
        for kind, _, path in checks:
            if kind!="bag":
                continue
            try:
                data=inspect(path)
            except (KeyError,ValueError,struct.error) as e:
                raise ValueError(f"Check Raven index for {path.name}: {e}") from e
            types=sorted(r["type"].split("/")[-1] for r in data["connections"].values())
            if types==["Imu","PointCloud2"]:
                jobs.extend((key,title,path) for key,title in RAVEN)
        if not jobs:
            raise ValueError("No indexed Raven bag with one IMU and one PointCloud2 stream. Check sources or disable Raven.")
    if cfg["photos"]!="off":
        folders=[Path(r["folder"]) for r in info["sources"] if r["kind"]=="photo" and r["medium"]=="wet"]
        if not folders:
            raise ValueError("Select Camera photos / Underwater for a single-lens photo set. Raw 360 video needs prepared views.")
        for root in folders:
            jobs.append(("sparse","Register underwater photos",root))
            if cfg["photos"]=="dense":
                jobs.append(("dense","Dense underwater pilot",root))
    return jobs


def work(dest, kind, layout):
    if not layout or kind not in ROLES:
        return dest
    relative=dest.relative_to(layout.output)
    role=ROLES[kind]
    folder=layout.write(relative,role)
    if folder!=getattr(layout,role)/relative:
        raise ValueError("Unexpected link in reconstruction storage")
    return folder


def files(kind,dest,layout):
    items=inventory(dest)
    base=work(dest,kind,layout)
    if base!=dest:
        return {"output":items, ROLES[kind]:inventory(base)}
    return items


def capacity(dest,layout,cfg,budget):
    roots=[dest] if not layout else [dest,layout.working,layout.cache]
    for path in roots:
        ancestor=next(p for p in [path,*path.parents] if p.exists())
        if shutil.disk_usage(ancestor).free < cfg["reserve_gib"]*GIB+budget:
            raise ValueError(f"Allow {budget/GIB:.2f} GiB plus {cfg['reserve_gib']:g} GiB free on {ancestor}.")


def read(folder,name):
    return json.loads((folder/name).read_bytes())


def verify_inputs(stages,rows,layout,progress):
    """Recheck selected reconstruction inputs at sign-off, including same-size edits."""
    for (kind,_,path),row in zip(stages,rows,strict=True):
        if kind=="decode":
            progress("Checking recording hash • "+path.name)
            decoded=work(Path(row["folder"]),kind,layout)/"decoded"
            if read(decoded,"decode.json")["sha256"]!=sha(path):
                raise ValueError("Raven recording changed. Check originals and start a new run.")
        elif kind=="sparse":
            progress("Checking photo hashes • "+path.name)
            if read(Path(row["folder"])/"sparse","run.json")["images"]!=inventory(path):
                raise ValueError("Photos changed. Check originals and start a new run.")


def run(kind,source,dest,state,layout,progress,export):
    cfg=state["pilots"]
    rows=state["rows"][:state["done"]]
    base=work(dest,kind,layout)

    def previous(key):
        row=next(r for r in reversed(rows) if r["kind"]==key)
        return work(Path(row["folder"]),key,layout)

    def update(name):
        progress("COLMAP • "+name.replace("_"," "))

    if kind in ("sparse","dense"):
        exe=doctor.executable("colmap")
        if not exe:
            raise ValueError("Install COLMAP 4.2 and refresh")
        if kind=="sparse":
            return register(source,dest,cfg,layout,exe,update)
        return densify(source,dest,base,previous("sparse"),cfg,layout,exe,update)

    from . import raven_review as rr
    capacity(dest,layout,cfg,5*source.stat().st_size+GIB)
    if kind=="decode":
        progress("Hashing the sensor recording")
        report=rr.decode(source,base/"decoded",progress=progress)
        detail=f"{report['sweeps']:,} sweeps • {report['returns']:,} returns • {report['imu']:,} IMU samples."
    elif kind in ("forward","reverse"):
        cache=previous("decode")/"decoded"
        opts=dict(reverse=True,minimum=.42,step=.052) if kind=="reverse" else {}
        report=rr.track(cache,base/"track",progress=progress,**opts)
        detail=f"{report['sweeps']:,} sweeps • path {report['path_m']:.2f} m • typical residual {report['typical_m']:.3f} m."
    elif kind=="audit":
        cache=previous("decode")/"decoded"
        stats=rr.audit(cache,previous("forward")/"track",previous("reverse")/"track",base/"audit")
        progress("Filtering against held-out laser returns")
        report=rr.finish(read(cache,"decode.json"),stats,base/"audit",dest)
        detail=(f"{report['count']:,} supported points • maximum disagreement {stats['max_m']:.3f} m • "
                f"worst 5 s {stats['worst5_m']:.3f} m • {stats['weak_sweeps']} weak sweeps • "
                f"{stats['rejected_steps']+stats['back_rejected']} rejected steps. Check diagnostics before joining.")
    else:
        folder=Path(rows[-1]["folder"])
        cloud=folder/"local.ply"
        record=read(folder,"review.json")
        if record["local_cloud"]!=sha(cloud):
            raise ValueError("Local cloud changed. Refresh.")
        export("surface",cloud,dest,{"metric":True,"title":"Raven local review - unjoined"},layout)
        return f"{record['count']:,} points in local metres. Unjoined Raven preview. Check axes and drift independently.",True
    write(dest/"stage.json",dict(kind=kind,path=str(base),detail=detail))
    return detail,kind=="audit"


def register(source,dest,cfg,layout,exe,update):
    from PIL import Image
    from .selection import views
    from .inspection import entries
    errors=[]
    photos=list(entries(source,errors))
    limit=24 if cfg["photos"]=="dense" else 200
    if errors or not 5<=len(photos)<=limit or any(p.suffix.lower() not in {".jpg",".jpeg",".png"} for p,s in photos):
        raise ValueError(f"Select only 5–{limit} readable JPEG or PNG views from one underwater camera.")
    for p,_ in photos:
        with Image.open(p) as im:
            if im.width==2*im.height:
                raise ValueError("Possible 360 panorama. Prepare perspective views first.")
    capacity(dest,layout,cfg,GIB+len(photos)*32*2**20+sum(s.st_size for _,s in photos))
    meta=dict(version=__version__,camera=cfg["camera"],params=cfg["params"])
    args=Namespace(colmap=exe,camera=cfg["camera"],params=cfg["params"],threads=2)
    sparse(args,source,dest/"sparse",meta,layout,progress=update)
    base=work(dest,"sparse",layout)/"sparse"
    names=set()
    counts={}
    tracks={}
    for file,digest in meta["components"].items():
        poses=views(base/"models"/Path(file).stem)
        if not poses.keys()<=meta["images"].keys() or sha(dest/"sparse"/file)!=digest:
            raise ValueError("Unexpected registered images or changed sparse export")
        counts[file]=len(poses)
        if any(not all(map(math.isfinite,pose)) for pose,_ in poses.values()):
            raise ValueError("Nonfinite camera pose")
        tracks[file]=len(set().union(*(ids for _,ids in poses.values())))
        if not tracks[file]:
            raise ValueError("No reconstructed tracks")
        names.update(poses)
    write(dest/"registration.json",dict(counts=counts,tracks=tracks,unregistered=sorted(set(meta["images"])-names)))
    message=(f"{len(names)}/{len(photos)} registered • components {len(counts)} • "
             f"{sum(tracks.values()):,} tracks. Unscaled. Inspect poses and rocks.")
    if cfg["photos"]=="dense":
        message+=" Resume for GPU stereo." if len(counts)==1 and len(names)==len(photos) else " Dense blocked. Recheck overlap."
    return message,True


def densify(source,dest,base,prior,cfg,layout,exe,update):
    from . import dense
    from .selection import views
    models=list((prior/"sparse"/"models").iterdir())
    if len(models)!=1:
        raise ValueError("Dense pilot needs one connected model. Inspect the sparse components.")
    names=sorted(views(models[0]))
    parent=layout.output/prior.relative_to(layout.working) if layout else prior
    inputs=read(parent/"sparse","run.json")["images"]
    if not 5<=len(names)<=24 or names!=sorted(inputs) or inventory(source)!=inputs:
        raise ValueError("Dense pilot needs all 5–24 photos registered and unchanged. Review the sparse fit.")
    _,gpu=doctor.probe(*doctor.PROGRAMS["NVIDIA GPU"])
    if "no devices" in gpu.lower():
        raise ValueError("Check NVIDIA drivers and CUDA support in COLMAP, or use the sparse output.")
    capacity(dest,layout,cfg,len(names)*480**2*32+GIB//2)
    selection=dest/"selection.txt"
    selection.write_text("\n".join(names)+"\n",encoding="utf8")
    target=base/"dense"
    args=Namespace(model=models[0],images=source,output=target,selection=selection,
                   edges=[480],reserve_gib=cfg["reserve_gib"],colmap=exe,run=True)
    dense.trial(args,layout,progress=update)
    result=read(target,"run.json")["outputs"]["480"]
    counts={}
    for name,label in (("fused.ply","cloud"),("mesh.ply","mesh")):
        path=target/"480"/name
        if sha(path)!=result[label]:
            raise ValueError("Dense output changed")
        with path.open("rb") as f:
            header=f.read(8192).split(b"end_header")[0].decode("ascii").splitlines()
        for field in (["vertex","face"] if label=="mesh" else ["vertex"]):
            number=next((int(l.split()[-1]) for l in header if l.startswith("element "+field+" ")),0)
            if number<=0:
                raise ValueError(f"Empty {field} set in {name}")
            counts[label+"_"+field]=number
        if base!=dest:
            shutil.copyfile(path,dest/name)
            if sha(dest/name)!=result[label]:
                raise ValueError("Dense copy differs")
    write(dest/"pilot.json",dict(counts=counts,outputs=result,work=str(target),status="UNSCALED"))
    return (f"{counts['cloud_vertex']:,} fused points • {counts['mesh_face']:,} faces. "
            "Unscaled preview. Check for inferred faces across real openings."),True

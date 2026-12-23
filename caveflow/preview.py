"""Read-only scene adapters for checked CaveFlow results. Never align separate frames."""
from dataclasses import dataclass
from pathlib import Path
import csv
import json
import struct

import numpy as np

from . import pilots, processing
from .model import read_ply
from .selection import views


@dataclass
class Scene:
    xyz: np.ndarray
    rgb: np.ndarray | None = None
    faces: np.ndarray | None = None
    lines: np.ndarray | None = None
    units: str = "m"
    note: str = ""
    cameras: np.ndarray | None = None
    look: np.ndarray | None = None
    names: list | None = None
    checks: np.ndarray | None = None
    errors: np.ndarray | None = None
    measure: str = ""
    error_unit: str = "m"
    check_names: list | None = None
    observations: np.ndarray | None = None

    def validate(self):
        for a in (self.xyz,self.cameras,self.look,self.checks,self.observations):
            if a is not None and (a.ndim!=2 or a.shape[1]!=3 or not len(a) or not np.isfinite(a).all()):
                raise ValueError("Invalid preview coordinates")
        if self.errors is not None and (len(self.errors)!=len(self.checks) or not np.isfinite(self.errors).all()
                                        or (self.errors<0).any()):
            raise ValueError("Invalid alignment diagnostic")
        if self.cameras is not None and len(self.cameras)!=len(self.names):
            raise ValueError("Missing camera or scanner labels")
        return self


def catalog(info,layout=None):
    """Recheck the latest run, including older compatible read-only checkpoints."""
    if not info:
        return []
    state,_,_=processing._prepare(info,layout.checked() if layout else None,False,review=True)
    if state["status"]=="Changed":
        raise ValueError("Cannot verify the saved results. Review Processing or open a trusted local file.")
    choices=[]
    sparse=None
    for i,row in enumerate(state["rows"][:state["done"]]):
        kind=row["kind"]
        folder=Path(row["folder"])
        title=row["title"].split(" • ",1)[-1]
        def add(label,key,path,context=None):
            choices.append((f"{i+1:02d}   {label}   /   {title}",key,path,context))
        if kind in ("surface","survey"):
            add("Survey" if kind=="survey" else "Surface",kind,folder/"export"/"model.glb")
        elif kind=="audit":
            add("Raven",kind,folder/"local.ply",pilots.work(folder,kind,layout)/"audit")
        elif kind=="sparse":
            sparse=pilots.work(folder,kind,layout)/"sparse"/"models"
            for p in sorted((folder/"sparse").glob("*.ply")):
                add("Sparse "+p.stem,kind,p,sparse/p.stem)
        elif kind=="dense" and sparse:
            models=list(sparse.iterdir())
            if len(models)!=1:
                raise ValueError("Ambiguous dense camera group")
            root=folder if layout else folder/"dense"/"480"
            add("Fused points","fused",root/"fused.ply",models[0])
            add("Triangle mesh","mesh",root/"mesh.ply",models[0])
    return choices


def read_export(path):
    """Bounded reader for a single CaveFlow GLB primitive in its original Z-up frame."""
    if path.stat().st_size>180_000_000:
        raise ValueError("Choose a smaller preview tile")
    with path.open("rb") as f:
        magic,v,size,n,j=struct.unpack("<4sIIII",f.read(20))
        if (magic,v,size,j)!=(b"glTF",2,path.stat().st_size,0x4E4F534A) or n>2**20:
            raise ValueError("Expected a CaveFlow GLB")
        doc=json.loads(f.read(n))
        length,tag=struct.unpack("<I4s",f.read(8))
        if tag!=b"BIN\0" or length!=size-28-n or doc["asset"]["generator"]!="OpenExploration":
            raise ValueError("Choose a CaveFlow export or use PLY")
        data=f.read(length)
    def array(i,typ):
        a=doc["accessors"][i]
        view=doc["bufferViews"][a["bufferView"]]
        dim=3 if typ=="VEC3" else 1
        count=a["count"]
        if (a["type"]!=typ or a["componentType"]!=(5126 if dim==3 else 5125)
                or not 0<count<=(3_000_000 if dim==3 else 6_000_000)
                or view["byteLength"]!=count*dim*4 or view["byteOffset"]<0):
            raise ValueError("Unsupported preview attribute")
        return np.frombuffer(data,"<f4" if dim==3 else "<u4",count*dim,view["byteOffset"]).reshape(-1,dim)
    p=doc["meshes"][0]["primitives"][0]
    xyz=array(p["attributes"]["POSITION"],"VEC3")[:,[0,2,1]].copy()
    xyz[:,1]*=-1
    c=array(p["attributes"]["COLOR_0"],"VEC3").clip(0,1)
    if len(c)!=len(xyz) or p["mode"] not in (0,1,4):
        raise ValueError("Invalid export geometry")
    rgb=np.rint(255*np.where(c<=.0031308,12.92*c,1.055*c**(1/2.4)-.055)).clip(0,255).astype("u1")
    result=Scene(xyz,rgb,note="Local export · Z up")
    if p["mode"]:
        ids=array(p["indices"],"SCALAR")
        if ids.max()>=len(xyz):
            raise ValueError("Invalid vertex index")
        if p["mode"]==1:
            result.lines=ids.reshape(-1,2)
        else:
            result.faces=ids.reshape(-1,3)
    return result.validate()


def camera(pose):
    """COLMAP stores a world-to-camera quaternion and translation."""
    w,x,y,z,*t=pose
    if abs(np.linalg.norm(pose[:4])-1)>.0001:
        raise ValueError("Invalid camera quaternion")
    r=np.array([[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],
                [2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],
                [2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]])
    return -r.T@t,r[2]


def residuals(path):
    with path.open("rb") as f:
        count,=struct.unpack("<Q",f.read(8))
        if not 0<count<=3_000_000:
            raise ValueError("Check the number of sparse landmarks")
        out=np.empty((count,4))
        ids=np.empty(count,dtype="u8")
        size=path.stat().st_size
        header=struct.Struct("<Q3d3xdQ")
        for i in range(count):
            ids[i],*row,n=header.unpack(f.read(header.size))
            out[i]=row
            if n>10_000_000 or f.tell()+8*n>size:
                raise ValueError("Truncated landmark track")
            f.seek(n*8,1)
        if f.read(1):
            raise ValueError("Unexpected sparse landmark data")
    return out[:,:3],out[:,3],ids


def load(item):
    _,kind,path,context=item
    if kind=="example":
        return example()
    if path.suffix.lower()==".glb":
        result=read_export(path)
        if kind=="survey":
            report=pilots.read(path.parent,"run.json")
            with (path.parent/"stations.csv").open(encoding="utf8",newline="") as f:
                labels=[r["station"] for r in csv.DictReader(f)]
            result.measure="Leg adjustment"
            result.checks=result.xyz[result.lines].mean(axis=1)
            result.check_names=[f"{labels[a]} to {labels[b]}" for a,b in result.lines]
            result.errors=np.linalg.norm(report["corrections_xyz_m"],axis=1)
            result.note=f"Adjusted survey · {report['cycles']} closed loops"
        return result.validate()
    result=Scene(*read_ply(path),units="units",note="Standalone PLY · units unverified")
    if kind=="audit":
        result.units="m"
        result.note="Local laser frame · unjoined"
        with np.load(context/"preview.npz",allow_pickle=False) as a:
            result.cameras=a["pose"][:,:,3]
            times=a["time"]
        with (context/"diagnostics.csv").open(newline="") as f:
            rows=list(csv.DictReader(f))
        if len(rows)!=len(times) or not np.allclose([float(r["sec"]) for r in rows],times,atol=1e-5,rtol=0):
            raise ValueError("Laser times disagree")
        result.names=[f"Scanner at {t:.2f} s" for t in times]
        result.check_names=result.names
        result.checks=result.cameras
        result.errors=np.array([float(r["start_delta_m"]) for r in rows])
        result.measure="Forward / reverse"
    elif kind in ("sparse","mesh","fused"):
        registered=views(context)
        result.names=sorted(registered)
        result.cameras,result.look=np.array([camera(registered[name][0]) for name in result.names]).transpose(1,0,2)
        result.checks,result.errors,result.check_names=residuals(context/"points3D.bin")
        result.measure="Sparse reprojection"
        result.error_unit="px"
        result.note="Unscaled · one camera group"
        if kind=="mesh":
            result.observations=read_ply(path.with_name("fused.ply"))[0]
    return result.validate()


def example():
    """A cutaway with a deliberate opening and an illustrative error field."""
    u,t=np.meshgrid(np.linspace(-6,6,161),np.linspace(-.32,3.55,89))
    r=2.35+.28*np.cos(1.2*u)+.19*np.sin(4*t+u)+.06*np.cos(12*t-3*u)
    x=u
    y=r*np.sin(t)+.32*np.sin(.9*u)
    z=-r*.77*np.cos(t)+.21*np.cos(u*.7)
    xyz=np.stack([x,y,z],axis=-1).reshape(-1,3)
    ids=np.arange(x.size).reshape(x.shape)
    a=ids[:-1,:-1].ravel()
    w=x.shape[1]
    faces=np.vstack([np.stack([a,a+1,a+w],1),np.stack([a+1,a+w+1,a+w],1)])
    hole=((u-1.9)**2+.7*(t-1.52)**2<.43).ravel()
    faces=faces[~hole[faces].any(axis=1)]
    keep,indices=np.unique(faces.ravel(),return_inverse=True)
    xyz=xyz[keep]
    tone=(.80+.09*np.cos(u*3+4*t)+.065*np.sin(11*t-2*u)+.03*np.cos(22*u)).ravel()[keep]
    rgb=(tone[:,None]*[231,188,137]).clip(0,255).astype("u1")
    cx=np.linspace(-5.5,5.5,13)
    cp=np.stack([cx,.19*np.sin(cx),.32*np.cos(.7*cx)],1)
    errors=.22+.2*np.cos(cx*2)+1.38*np.exp(-((cx-2.8)**2))
    names=[f"Example camera {i+1}" for i in range(len(cx))]
    return Scene(xyz,rgb,indices.reshape(-1,3),note="Synthetic cutaway · example errors",
                 cameras=cp,look=np.tile([0.,1.,.1],(len(cp),1)),names=names,checks=cp,
                 errors=errors,measure="Illustrative offset",error_unit="px",check_names=names).validate()

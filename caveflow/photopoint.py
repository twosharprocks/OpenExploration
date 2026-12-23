"""Triangulate original COLMAP image observations without moving any cameras."""
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import struct

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .__main__ import sha
from .holdout import camera
from .selection import views

# Parameter counts for the guided pipeline and two common pinhole variants.
MODELS = {0:3, 1:4, 2:4, 3:5, 4:8, 5:8}
MIN_ANGLE = 3.0
MAX_PX = 3.0


@dataclass(frozen=True)
class Lens:
    size: tuple
    model: int
    params: tuple

    def __post_init__(self):
        w,h=self.size
        if (not 0<min(w,h)<=max(w,h)<=16384 or w*h>80_000_000 or
                MODELS.get(self.model)!=len(self.params) or not np.isfinite(self.params).all()
                or min(self.parts()[0])<=0):
            raise ValueError("Invalid camera intrinsics or dimensions")

    def parts(self):
        p=self.params
        if self.model in (0,2,3):
            return (p[0],p[0]),p[1:3],p[3:]
        return p[:2],p[2:4],p[4:]

    def pixel(self,xy):
        f,c,k=self.parts()
        x,y=np.asarray(xy).T
        s=x*x+y*y
        if self.model==5:
            r=np.sqrt(s)
            a=np.arctan(r)
            t=a*a
            gain=np.divide(a,r,out=np.ones_like(r),where=r>0)*(1+t*(k[0]+t*(k[1]+t*(k[2]+t*k[3]))))
            x,y=x*gain,y*gain
        elif k:
            gain=1+s*(k[0]+(k[1]*s if len(k)>1 else 0))
            p,q=k[2:] if self.model==4 else (0.,0.)
            x,y=x*gain+2*p*x*y+q*(s+2*x*x),y*gain+p*(s+2*y*y)+2*q*x*y
        return np.array([x,y]).T*f+c

    def ray(self,uv):
        uv=np.asarray(uv,float)
        if uv.shape!=(2,) or not ((uv>=0)&(uv<self.size)).all():
            raise ValueError("Mark inside the original image")
        f,c,_=self.parts()
        xy=(uv-c)/f
        # Invert the same model used to reproject. Reject singular or folded regions.
        for _ in range(24):
            if not np.isfinite(xy).all() or np.linalg.norm(xy)>100:
                break
            err=self.pixel(xy)-uv
            jac=np.stack([(self.pixel(xy+d)-self.pixel(xy-d))/2e-6 for d in np.eye(2)*1e-6],1)
            if np.linalg.det(jac)<=1e-7 or min(jac.diagonal())<=0:
                break
            if np.linalg.norm(err)<1e-7:
                v=np.r_[xy,1.]
                return v/np.linalg.norm(v)
            xy-=np.linalg.solve(jac,err)
        raise ValueError("Cannot invert this lens here. Choose a view nearer the image centre.")


@dataclass
class Frame:
    lens: Lens
    rotation: np.ndarray
    centre: np.ndarray

    def project(self,xyz):
        v=self.rotation@(xyz-self.centre)
        if v[2]<=0:
            raise ValueError("Point behind camera. Check the marked rock and poses.")
        return self.lens.pixel(v[:2]/v[2])


def solve(frames,marks):
    """Equal-weight nearest intersection of unit rays, checked in original pixels."""
    if not 2<=len(marks)<=32 or not marks.keys()<=frames.keys():
        raise ValueError("Choose 2 to 32 distinct registered photos")
    names=sorted(marks)
    origins=np.array([frames[n].centre for n in names])
    rays=np.array([frames[n].rotation.T@frames[n].lens.ray(marks[n]) for n in names])
    span=np.linalg.norm(origins[:,None]-origins,axis=2)
    if span.max()==0 or np.any(span[np.triu_indices(len(names),1)]<=span.max()*1e-7):
        raise ValueError("Use different camera positions. Rotating in place gives no depth.")
    angles=np.degrees(np.arccos(np.clip(np.abs(rays@rays.T),0,1)))
    angle=float(angles.max())
    if angle<MIN_ANGLE:
        raise ValueError(f"Only {angle:.2f}° of parallax. Choose more widely spaced photos.")
    # Work near the camera centres even when the original frame has a large offset.
    ref=origins.mean(0)
    a=np.eye(3)-rays[:,:,None]*rays[:,None,:]
    b=(a@(origins-ref)[:,:,None])[:,:,0]
    def intersect(A,B):
        if np.linalg.cond(A)>1e7:
            raise ValueError("Weak depth. Add a view from another position.")
        return ref+np.linalg.solve(A,B)
    A,B=a.sum(0),b.sum(0)
    point=intersect(A,B)
    errors={}
    held={}
    for j,n in enumerate(names):
        frame=frames[n]
        uv=frame.project(point)
        if not ((uv>=0)&(uv<frame.lens.size)).all():
            raise ValueError("Reprojection outside the image. Check the marks.")
        errors[n]=float(np.linalg.norm(uv-marks[n]))
        if len(names)>2:
            xyz=intersect(A-a[j],B-b[j])
            held[n]=float(np.linalg.norm(frame.project(xyz)-marks[n]))
    peak=max(errors.values())
    return dict(xyz=point.tolist(),angle_deg=angle,errors_px=errors,held_out_px=held,
                passed=bool(held and peak<=MAX_PX and max(held.values())<=2*MAX_PX))


def lenses(path):
    result={}
    with path.open("rb") as f:
        count,=struct.unpack("<Q",f.read(8))
        if not 1<=count<=10000:
            raise ValueError("Invalid camera count")
        for _ in range(count):
            key,model,w,h=struct.unpack("<IIQQ",f.read(24))
            if model not in MODELS or key in result:
                raise ValueError("Unsupported or duplicate camera. Use a registered CaveFlow lens.")
            n=MODELS[model]
            result[key]=Lens((w,h),model,struct.unpack("<"+"d"*n,f.read(n*8)))
        if f.read(1):
            raise ValueError("Unexpected camera file length")
    return result


class Photos:
    def __init__(self,frames,hashes,root=None,files=None,example=None):
        self.frames=frames
        self.hashes=hashes
        self.root=root
        self.files=files or {}
        self.example=example
        self.cache={}

    def original(self,name):
        if name not in self.frames:
            raise ValueError("Unknown registered photo")
        if self.example is not None:
            return render_example(self.example,self.frames[name])
        p=self.root/name
        if (p.suffix.lower() not in (".jpeg",".jpg",".png") or p.resolve(strict=True)!=p
                or not p.is_relative_to(self.root) or p.stat().st_size>160_000_000):
            raise ValueError("Choose an original JPEG or PNG inside the selected source")
        raw=p.read_bytes()
        if sha256(raw).hexdigest()!=self.hashes[name]:
            raise ValueError("Photo changed since registration. Check the original source.")
        with Image.open(BytesIO(raw),formats=("JPEG","PNG")) as im:
            if im.size!=self.frames[name].lens.size or im.getexif().get(274,1)!=1:
                raise ValueError("Camera size or orientation disagrees with the original")
            return im.convert("RGB")

    def verify(self,names,progress=None):
        if any(sha(p)!=digest for p,digest in self.files.items()):
            raise ValueError("Camera or registration data changed. Reopen the originals.")
        for i,name in enumerate(sorted(set(names))):
            if progress:
                progress(i,len(names))
            if self.root:
                p=self.root/name
                if p.resolve(strict=True)!=p or sha(p)!=self.hashes[name]:
                    raise ValueError("A marked photograph has changed. Check the original source.")

    def mark(self,marks,confirmed=None,plate=None):
        result=solve(self.frames,marks)
        if not result["passed"]:
            raise ValueError("Use three or more consistent observations from different positions.")
        photo=dict(pixels={k:list(v) for k,v in marks.items()},
                   originals={k:self.hashes[k] for k in marks},registration=list(self.files.values()),
                   result=result)
        if plate is not None:
            import re
            from .tag_tri import centre
            if (confirmed or not isinstance(plate,dict) or
                    not re.fullmatch(r"OE-0(0[1-9]|10)",str(plate.get("label",""))) or
                    not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}",str(plate.get("deployment",""))) or
                    not isinstance(plate.get("records"),dict) or
                    set(plate["records"])!={"registry","log"} or
                    any(not re.fullmatch("[0-9a-f]{64}",str(h)) for h in plate["records"].values()) or
                    not isinstance(plate.get("corners"),dict) or plate["corners"].keys()!=marks.keys()):
                raise ValueError("Invalid plate reference")
            for n,p in plate["corners"].items():
                if np.shape(p)!=(4,2) or not np.allclose(centre(self.frames[n].lens,p),marks[n],rtol=0,atol=1e-6):
                    raise ValueError("Plate centre differs from the saved observations")
            photo["plate"]={k:plate[k] for k in ("label","deployment","records","corners")}
        if confirmed:
            photo["confirmed"]={}
            for name,item in confirmed.items():
                source=item["source"]
                if (name not in marks or source==name or source not in self.frames
                        or item["original"]!=self.hashes[source]
                        or not -1<=item["correlation"]<=1.000001 or not 0<=item["roundtrip_px"]<=1.5):
                    raise ValueError("Invalid confirmed suggestion history")
                self.frames[source].lens.ray(item["seed"])
                photo["confirmed"][name]={k:item[k] for k in
                    ("source","seed","original","correlation","roundtrip_px")}
        return {"photo":photo,"label":plate["label"]} if plate else {"photo":photo}

    def position(self,record):
        # Recompute rather than trusting stored coordinates, including on draft reload.
        key=json.dumps(record,sort_keys=True,allow_nan=False)
        if key not in self.cache:
            expected=self.mark(record["pixels"],plate=record.get("plate"))["photo"]
            if (record["originals"]!=expected["originals"] or record["registration"]!=expected["registration"]
                    or not np.allclose(expected["result"]["xyz"],record["result"]["xyz"],rtol=1e-11,atol=1e-10)):
                raise ValueError("Mismatched photo evidence. Check the registration and picks.")
            if len(self.cache)>=2048:
                self.cache.clear()
            self.cache[key]=expected["result"]["xyz"]
        return np.array(self.cache[key])


def registered(ply,folder,root):
    """Bind one sparse component to its own registration and unmodified originals."""
    ply,folder,root=(Path(p).resolve(strict=True) for p in (ply,folder,root))
    manifest=ply.with_name("run.json")
    files={p:sha(p) for p in (manifest,ply,folder/"images.bin",folder/"cameras.bin",folder/"points3D.bin")}
    info=json.loads(manifest.read_bytes())
    if info["components"].get(ply.name)!=files[ply] or folder.name!=ply.stem:
        raise ValueError("Select the original sparse component for this camera group")
    from .model import read_ply
    from .preview import residuals
    xyz=read_ply(ply)[0]
    model=residuals(folder/"points3D.bin")[0]
    def ordered(points):
        p=points.astype("f4")
        return p[np.lexsort(p.T)]
    if len(xyz)!=len(model) or not np.array_equal(ordered(xyz),ordered(model)):
        raise ValueError("Camera component does not match the registered sparse coordinates")
    cams=lenses(folder/"cameras.bin")
    frames={}
    hashes={}
    for name,(pose,_,key) in views(folder,with_camera=True).items():
        if (name not in info["images"] or key not in cams or ":" in name or "\\" in name
                or (root/name).resolve(strict=True)!=root/name or not (root/name).is_relative_to(root)):
            raise ValueError("Photo missing or outside registration")
        hashes[name]=info["images"][name]
        frames[name]=Frame(cams[key],*camera(pose))
    if len(set(hashes.values()))!=len(frames) or len(frames)<3:
        raise ValueError("Need three distinct registered originals")
    photos=Photos(frames,hashes,root,files)
    photos.verify([])
    return photos


def practice(data):
    frames={}
    for i,x in enumerate((-2.8,0.,2.8,1.5)):
        frames[f"View {i+1}"]=Frame(Lens((1440,960),1,(965.,965.,720.,480.)),
                                     np.diag([1.,-1.,-1.]),np.array([x,1.7 if i==3 else -.3,12.]))
    return Photos(frames,{n:data.hashes[0]+"-"+n for n in frames},example=data)


def render_example(data,frame):
    from .viewport import mesh
    im=Image.new("RGB",frame.lens.size,(12,30,42))
    q=(data.scene.xyz-frame.centre)@frame.rotation.T
    uv=q[:,:2]/q[:,2:]*965+[720,480]
    mesh(im,np.c_[uv,-q[:,2]*100],data.scene.rgb,data.scene.faces,np.inf,False)
    draw=ImageDraw.Draw(im)
    try:
        font=ImageFont.load_default(size=22)
    except TypeError:  # Pillow 10.0
        font=ImageFont.load_default()
    for label,i in zip(data.labels,data.anchors):
        x,y=uv[i]
        draw.ellipse((x-10,y-10,x+10,y+10),fill="#102634",outline="#ffca65",width=3)
        draw.ellipse((x-2,y-2,x+2,y+2),fill="white")
        draw.text((x+14,y-19),label,fill="white",stroke_width=2,stroke_fill="#102634",font=font)
    return im

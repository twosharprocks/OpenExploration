"""Manual registration of two independent, immutable sets of 3D observations."""
from dataclasses import dataclass
from pathlib import Path
import csv
from copy import deepcopy
import json
import math
import shutil
from uuid import uuid4

import numpy as np

from . import __version__, model, preview, project, survey, viewport
from .__main__ import sha, write
from .storage import _local


@dataclass
class Dataset:
    scene: preview.Scene
    title: str
    kind: str
    paths: tuple
    hashes: tuple
    labels: tuple = ()
    anchors: tuple = ()
    photos: object = None

    def identity(self):
        return dict(kind=self.kind, files=list(self.hashes), vertices=len(self.scene.xyz),
                    units=self.scene.units)

    def verify(self):
        if self.paths and tuple(sha(p) for p in self.paths)!=self.hashes:
            raise ValueError("Source changed. Reopen both originals and check the matches.")


def targets(path):
    with path.open(encoding="utf-8-sig",newline="") as f:
        fields=next(csv.reader(f),[])
    keys=("station","x_m","y_m","z_m") if "station" in fields else ("id","east_m","north_m","up_m")
    labels=[]
    coords=[]
    for row in survey.rows(path,keys):
        labels.append(row[keys[0]])
        coords.append([survey.number(row[k]) for k in keys[1:]])
        if len(labels)>100000:
            raise ValueError("Select a smaller target table")
    if not all(labels) or len(set(labels))!=len(labels) or len(labels)<3:
        raise ValueError("Use at least three distinct named stations or targets")
    return tuple(labels),np.array(coords)


def sample(moving):
    """Two independent visits to a small synthetic floor with named reference marks."""
    x,y=np.meshgrid(np.linspace(-4,4,97),np.linspace(-2.5,2.5,61))
    z=.35*np.sin(1.5*x)*np.cos(1.3*y)+.13*y+.24*np.cos(3*y+x)+.06*np.sin(6*x-y)
    a=np.array([8,48,84,21,51,88])
    b=np.array([49,40,52,12,10,15])
    anchors=b*len(x[0])+a
    for i,j in zip(a,b):
        z+=.85*np.exp(-((x-x[j,i])**2+(y-y[j,i])**2)/.19)
    xyz=np.stack((x,y,z),-1).reshape(-1,3)
    k=np.arange(x.size).reshape(x.shape)[:-1,:-1].ravel()
    faces=np.vstack([np.stack((k,k+1,k+97),1),np.stack((k+1,k+98,k+97),1)])
    rgb=np.clip((.8+.16*np.sin(1.8*x+2*y)+.12*z).reshape(-1,1)*[214,180,137],0,255).astype("u1")
    if moving:
        a=.24
        c,s=np.cos(a),np.sin(a)
        xyz=xyz@np.array([[c,-s,0],[s,c,0],[0,0,1]])+[1.17,-.62,.28]
        xyz[:,2]+=.018*np.sin(x.ravel()*1.3)
    key="moving" if moving else "fixed"
    return Dataset(preview.Scene(xyz,rgb,faces),"Practice · "+key,"sample",(),("floor-v1-"+key,),
                   tuple("ABCDEF"),tuple(map(int,anchors)))


def load(item):
    title,kind,path,context=item
    if kind=="sample":
        return sample(context)
    path=path.resolve(strict=True)
    paths=(path,)
    if kind=="survey":
        paths+=(path.parent/"stations.csv",)
    if kind in ("sparse","mesh","fused"):
        paths+=(context/"images.bin",context/"points3D.bin")
    if kind=="audit":
        paths+=(context/"preview.npz",context/"diagnostics.csv")
    if kind=="mesh":
        paths+=(path.with_name("fused.ply"),)
    hashes=tuple(sha(p) for p in paths)
    labels=()
    if path.suffix.lower()==".csv":
        labels,xyz=targets(path)
        scene=preview.Scene(xyz,note="Metric targets").validate()
    elif kind=="survey":
        labels,xyz=targets(paths[1])
        scene=preview.read_export(path)
        if len(scene.xyz)!=len(labels) or not np.array_equal(scene.xyz,xyz.astype("f4")):
            raise ValueError("Station coordinates disagree with the export")
        scene.xyz=xyz
    else:
        scene=preview.load(item)
    data=Dataset(scene,title,kind,paths,hashes,labels,tuple(range(len(labels))))
    data.verify()
    return data


def pick(data,view,size,mouse,tolerance=10):
    """Return an actual surface hit or a snapped point. Never infer depth in empty space."""
    s=data.scene
    project_xy,_=viewport.transform(s,view,size)
    p=project_xy(s.xyz)
    near=p[:,2].max()-np.ptp(p[:,2])*view.trim/100 if view.trim else np.inf
    valid=viewport.visible(p,size,near)
    if data.anchors:
        ids=np.asarray(data.anchors)
        d=np.linalg.norm(p[ids,:2]-mouse,axis=1)
        d[~valid[ids]]=np.inf
        i=int(d.argmin())
        if d[i]<=tolerance+3:
            return dict(vertex=int(ids[i]),label=data.labels[i])
        if len(ids)==len(s.xyz):
            raise ValueError("Click a station or target marker")
    if s.faces is not None and len(s.faces)<=500000 and not view.points:
        best=None
        for start in range(0,len(s.faces),40000):
            tri=p[s.faces[start:start+40000]]
            a,b,c=tri.transpose(1,0,2)
            dx,dy=(np.array(mouse)-a[:,:2]).T
            bx,by=(b[:,:2]-a[:,:2]).T
            cx,cy=(c[:,:2]-a[:,:2]).T
            det=bx*cy-by*cx
            ok=(np.abs(det)>1e-10)&(tri[:,:,2].max(1)<=near)
            divisor=np.where(ok,det,1.)
            u=(cy*dx-cx*dy)/divisor
            v=(bx*dy-by*dx)/divisor
            ok&=(u>=0)&(v>=0)&(u+v<=1)
            if ok.any():
                z=(1-u-v)*a[:,2]+u*b[:,2]+v*c[:,2]
                i=int(np.argmax(np.where(ok,z,-np.inf)))
                if best is None or z[i]>best[0]:
                    best=z[i],dict(face=start+i,weights=[float(1-u[i]-v[i]),float(u[i]),float(v[i])])
        if best:
            return best[1]
    else:
        d=np.linalg.norm(p[:,:2]-mouse,axis=1)
        best=d[valid].min(initial=np.inf)
        if best<=tolerance:
            ids=np.flatnonzero(valid & (d<=best+.6) & (d<=tolerance))
            return dict(vertex=int(ids[p[ids,2].argmax()]))
    raise ValueError("No surface here. Zoom in or pick another angle.")


def position(data,mark):
    s=data.scene
    if sum(k in mark for k in ("photo","vertex","face"))!=1:
        raise ValueError("Choose one valid 3D or photographic mark")
    if "photo" in mark:
        if data.photos is None:
            raise ValueError("Open Photos on the original side before loading these matches")
        return data.photos.position(mark["photo"])
    if "vertex" in mark:
        k=mark["vertex"]
        if type(k) is int and 0<=k<len(s.xyz):
            return s.xyz[k].astype(float)
    else:
        k=mark["face"]
        w=np.array(mark["weights"],float)
        if (type(k) is int and s.faces is not None and 0<=k<len(s.faces) and
                w.shape==(3,) and (w>=-1e-12).all() and abs(w.sum()-1)<1e-10):
            return w@s.xyz[s.faces[k]]
    raise ValueError("Mark no longer belongs to the selected geometry")


def controls(datasets,pairs):
    fixed,moving=datasets
    result=[]
    used=set()
    for pair in pairs:
        name=pair["id"]
        if (not isinstance(name,str) or not name.strip() or name!=name.strip() or len(name)>100
                or not name.isprintable() or name[0] in "=+-@"):
            raise ValueError("Use a plain, nonempty point name")
        if pair["role"] not in ("fit","check"):
            raise ValueError("Choose Fit or Check")
        a=position(fixed,pair["fixed"])
        b=position(moving,pair["moving"])
        plates=[pair[k].get("photo",{}).get("plate") for k in ("fixed","moving")]
        keys={(p["deployment"],p["label"]) for p in plates if p}
        if len(keys)>1 or (all(plates) and plates[0]["records"]!=plates[1]["records"]):
            raise ValueError("Use the same plate, deployment, registry and placement log on both sides")
        if used & keys:
            raise ValueError("Each fixed plate can contribute only one independent control")
        used.update(keys)
        result.append(dict(zip(survey.CONTROL_FIELDS,[name,pair["role"],*b.tolist(),*a.tolist()])))
    if len({r["id"] for r in result})!=len(result):
        raise ValueError("Give each pair a unique name")
    return result


def assess(datasets,pairs,limit,scale=False):
    fixed,moving=datasets
    if fixed.identity()==moving.identity() or fixed.hashes[0]==moving.hashes[0]:
        raise ValueError("Choose distinct observations")
    if (fixed.kind=="sample")!=(moving.kind=="sample"):
        raise ValueError("Keep practice and real observations separate")
    if moving.kind=="audit":
        raise ValueError("Keep the Raven reference on the fixed side")
    if fixed.scene.units!="m":
        raise ValueError("Select a metric reference or confirm the fixed PLY uses metres")
    if moving.scene.units!="m" and not scale:
        raise ValueError("Enable Solve scale for an unscaled model or confirm PLY metres")
    if moving.scene.units=="m" and scale:
        raise ValueError("Scale is locked for metric models")
    if not math.isfinite(limit) or limit<=0:
        raise ValueError("Enter a positive tolerance in metres")
    rows=controls(datasets,pairs)
    if sum(row["role"]=="fit" for row in rows)<3:
        raise ValueError("Choose three well-spaced fit pairs")
    m,t,info=survey.control_fit(rows,limit,scale,preview=True)
    a,b=[np.stack([position(ds,p[key]) for p in pairs]) for ds,key in zip(datasets,("fixed","moving"))]
    check=np.array([p["role"]=="check" for p in pairs])
    vector=b@m+t-a
    errors=np.linalg.norm(vector,axis=1)
    info.update(before_m=None if scale else np.linalg.norm(b-a,axis=1).tolist(),
                offsets_m=vector.tolist(),fit_rms_m=float(np.mean(errors[~check]**2)**.5),
                check_rms_m=float(np.mean(errors[check]**2)**.5) if check.any() else None,
                peak_m=float(errors.max()),passed=bool(check.sum()>=2 and errors.max()<=limit))
    return info


def corrected(xyz,report):
    return xyz@np.asarray(report["row_matrix"])+np.asarray(report["translation_m"])


def draft(datasets,pairs,limit,scale):
    controls(datasets,pairs)
    saved=deepcopy(pairs)
    for ds,key in zip(datasets,("fixed","moving")):
        for pair in saved:
            if "photo" in pair[key]:
                record=pair[key]["photo"]
                pair[key]=ds.photos.mark(record["pixels"],record.get("confirmed"),record.get("plate"))
    return dict(schema=1,version=__version__,sources=[d.identity() for d in datasets],
                pairs=saved,limit_m=limit,solve_scale=scale)


def verify_photos(datasets,pairs,parent=None):
    for ds,key in zip(datasets,("fixed","moving")):
        names={n for p in pairs if "photo" in p[key] for n in p[key]["photo"]["pixels"]}
        names.update(v["source"] for p in pairs if "photo" in p[key]
                     for v in p[key]["photo"].get("confirmed",{}).values())
        if names:
            if not ds.photos:
                raise ValueError("Open Photos on the original side to verify these marks")
            if parent and ds.photos.root and (parent.is_relative_to(ds.photos.root) or
                    any(parent.is_relative_to(p.parent) for p in ds.photos.files)):
                raise ValueError("Use a destination outside the original photos and registration")
            ds.photos.verify(names)


def restore(datasets,path):
    if path.stat().st_size>4_000_000:
        raise ValueError("Select a CaveFlow matches file")
    data=json.loads(path.read_bytes())
    if data["schema"]!=1 or data["sources"]!=[d.identity() for d in datasets]:
        raise ValueError("Select the original inputs in their original order and check PLY units")
    if type(data["solve_scale"]) is not bool or not 0<float(data["limit_m"])<math.inf:
        raise ValueError("Check the saved settings")
    if not isinstance(data["pairs"],list) or len(data["pairs"])>2000:
        raise ValueError("Check the saved pair list")
    state=draft(datasets,data["pairs"],float(data["limit_m"]),data["solve_scale"])
    verify_photos(datasets,state["pairs"])
    return state


def save(parent,datasets,pairs,limit,scale,approved=None,layout=None,protected=()):
    """Write a fresh review directory. Only a fully checked acceptance gets a receipt."""
    parent=Path(parent).resolve(strict=True)
    _local(parent)
    if layout:
        layout=layout.checked()
        if not parent.is_relative_to(layout.output):
            raise ValueError("Use the configured output folder")
    if any(parent.is_relative_to(Path(p).resolve()) for p in protected):
        raise ValueError("Choose a folder outside the source folders and guided checkpoints")
    if not math.isfinite(limit) or limit<=0:
        raise ValueError("Enter a positive tolerance")
    for d in datasets:
        d.verify()
        if any(parent.is_relative_to(p.parent) for p in d.paths):
            raise ValueError("Keep the results outside both source directories")
    saved=draft(datasets,pairs,limit,scale)
    verify_photos(datasets,pairs,parent)
    if len(json.dumps(saved,indent=2).encode())>3_999_000:
        raise ValueError("Split large sets of photo observations into smaller reviews")
    if approved is not None:
        report=assess(datasets,pairs,limit,scale)
        if not report["passed"] or approved!=saved:
            raise ValueError("Controls changed or failed. Preview again.")
    moving=datasets[1].scene
    budget=16*1024**2
    if approved is not None:
        budget+=len(moving.xyz)*64+(0 if moving.faces is None else len(moving.faces)*24)
    if shutil.disk_usage(parent).free<budget:
        raise ValueError("Insufficient space for this export")
    root=parent/(("alignment-" if approved is not None else "picks-")+uuid4().hex[:12])
    root.mkdir()
    write(root/"matches.json",saved)
    if approved is None:
        return root
    with (root/"controls.csv").open("x",encoding="utf8",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=survey.CONTROL_FIELDS)
        writer.writeheader()
        writer.writerows(controls(datasets,pairs))
    xyz,verified=survey.register(moving.xyz,root/"controls.csv",limit,scale)
    if verified["residuals_m"]!=report["residuals_m"]:
        raise ValueError("Control replay disagrees with preview")
    rgb=moving.rgb if moving.rgb is not None else np.tile(np.array([95,168,160],"u1"),(len(xyz),1))
    mode=1 if moving.lines is not None else 4 if moving.faces is not None else 0
    model.glb(root/"aligned.glb",xyz,rgb,moving.lines if mode==1 else moving.faces,mode)
    check=preview.read_export(root/"aligned.glb")
    rounded=float(np.linalg.norm(check.xyz.astype(float)-xyz,axis=1).max())
    actual=Dataset(check,"Export","file",(),())
    exported_errors={}
    photo_points={}
    for pair in saved["pairs"]:
        key=pair["id"]
        if "photo" in pair["moving"]:
            # A triangulated feature need not coincide with an exported mesh vertex.
            q=corrected(position(datasets[1],pair["moving"]),report)
            photo_points[key]=q.tolist()
        else:
            q=position(actual,pair["moving"])
        exported_errors[key]=float(np.linalg.norm(q-position(datasets[0],pair["fixed"])))
    if rounded>limit or max(exported_errors.values())>limit:
        raise ValueError("GLB precision exceeds tolerance. Use local coordinates. No acceptance recorded.")
    if datasets[1].labels:
        with (root/"targets.csv").open("x",encoding="utf8",newline="") as f:
            writer=csv.writer(f)
            writer.writerow(["id","east_m","north_m","up_m"])
            for key,k in zip(datasets[1].labels,datasets[1].anchors):
                if key[0] in "=+-@":
                    key="'"+key
                writer.writerow([key,*xyz[k]])
    if moving.cameras is not None:
        directions=None if moving.look is None else (moving.look@np.array(report["row_matrix"])/report["scale"]).tolist()
        write(root/"poses.json",dict(names=moving.names,centres_m=corrected(moving.cameras,report).tolist(),
                                     forward=directions))
    for d in datasets:
        d.verify()
    verify_photos(datasets,pairs,parent)
    write(root/"alignment.json",dict(version=__version__,status="accepted separate copy",
           transformed_photo_points_m=photo_points,
           example=datasets[0].kind=="sample",sources=saved["sources"],fit=report,
           convention="moving XYZ @ row_matrix + translation_m = fixed local XYZ in metres",
           max_glb_rounding_m=rounded,export_residuals_m=exported_errors,
           outputs={p.name:sha(p) for p in root.iterdir()}))
    return root

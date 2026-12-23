"""Read-only plate checks in an existing registered photo group."""
from hashlib import sha256
import re

import numpy as np
from PIL import Image

from . import photopoint as pp, tags


def opencv():
    try:
        import cv2 as cv
        if hasattr(getattr(cv,"aruco",None),"ArucoDetector"):
            return cv
    except ImportError:
        pass
    raise ValueError('Install marker support with python -m pip install ".[tags]"')


def centre(lens, corners):
    a,b,c,d=(lens.ray(p) for p in corners)
    q=np.cross(np.cross(a,c),np.cross(b,d))
    if abs(q[2])<1e-10:
        raise ValueError("Unstable plate diagonals")
    return lens.pixel(q[:2]/q[2]).tolist()


def ranked(frames, views):
    # Start with the largest clear observation. Favour a wide baseline thereafter.
    names=sorted(views)
    rays=np.array([frames[n].rotation.T@frames[n].lens.ray(views[n]["pixel"]) for n in names])
    score=np.array([views[n]["min_side_px"] for n in names])
    spread=np.ones(len(names))
    order=[]
    for _ in range(min(32,len(names))):
        i=int(np.argmax(score*(.05+spread)))
        score[i]=-1
        order.append(names[i])
        spread=np.minimum(spread,np.sqrt(np.maximum(0,1-(rays@rays[i])**2)))
    return order


def reconstruct(frames,item,cal):
    views=item["views"]
    names=item["best"]=ranked(frames,views)
    if len(names)<3:
        raise ValueError("Need three clear views")
    results=[]
    item["fits"]=results
    for i in range(5):
        def pixel(n):
            return views[n]["pixel"] if i==0 else views[n]["corners"][i-1]
        fit=pp.solve(frames,{n:pixel(n) for n in names})
        results.append(fit)
        if not fit["passed"]:
            raise ValueError("Inconsistent corner or centre projections")
        # Never silently drop discrepancies beyond the solver's 32-view limit.
        extra={n:float(np.linalg.norm(frames[n].project(fit["xyz"])-pixel(n)))
               for n in views.keys()-set(names)}
        fit["extra_px"]=extra
        if max(extra.values(),default=0)>2*pp.MAX_PX:
            raise ValueError("Additional views disagree")
    xyz=np.array([r["xyz"] for r in results])
    edges=np.roll(xyz[1:],-1,axis=0)-xyz[1:]
    length=np.linalg.norm(edges,axis=1)
    if min(length)<=0:
        raise ValueError("Collapsed plate")
    unit=edges/length[:,None]
    wh=(length[:2]+length[2:])/2
    item.update(width_units=float(wh[0]),height_units=float(wh[1]),
                worst_omitted_px=max(max(r["held_out_px"].values()) for r in results))
    if (max(length)/min(length)>1.08 or
            np.max(np.abs((unit*np.roll(unit,1,axis=0)).sum(axis=1)))>.08 or
            np.max(np.linalg.norm((xyz[1:3]+xyz[3:])/2-xyz[0],axis=1))>.03*min(length)):
        raise ValueError("Plate shape disagrees")
    item["status"]="Tie only"
    if cal[0]=="measured":
        scales=np.array(cal[1:3])/(1000*wh)
        if max(scales)/min(scales)>1.05:
            raise ValueError("Axis scales disagree")
        item.update(status="Measured",m_per_unit=float(np.mean(scales)),
                    axis_m_per_unit=scales.tolist(),measurement_mm=list(cal[1:4]))


def compare(plates,metric):
    measured=[item for item in plates.values() if "m_per_unit" in item]
    if not measured:
        return None
    scales=[q["m_per_unit"] for q in measured]
    median=float(np.median(scales))
    for item in measured:
        others=[q["m_per_unit"] for q in measured if q is not item]
        s=item["m_per_unit"]
        if metric:
            item["size_error_pct"]=100*(1/s-1)
        if others:
            item["vs_others_pct"]=float(100*(s/np.median(others)-1))
        item["vs_median_pct"]=100*(s/median-1)
        if (abs(item.get("size_error_pct",0))>5 or abs(item["vs_median_pct"])>5
                or (len(scales)==2 and max(scales)/min(scales)>1.05)):
            item["status"]="Review scale"
    return median


def transfer(report,key):
    item=report["plates"][key]
    if report["synthetic"] or item["status"] not in ("Tie only","Measured"):
        raise ValueError("Review this plate before using it as a control")
    picks={n:item["views"][n]["pixel"] for n in item["best"]}
    return picks,dict(label=key,deployment=report["deployment"],records=report["records"],
                      corners={n:item["views"][n]["corners"] for n in picks})


def scan(group,reg,log,metric,progress=lambda i,n: None):
    cv=opencv()
    dictionary,turns,_=tags.reference(cv)
    params=cv.aruco.DetectorParameters()
    params.cornerRefinementMethod=cv.aruco.CORNER_REFINE_SUBPIX
    detector=cv.aruco.ArucoDetector(dictionary,params)
    plates={}
    excluded=[]
    for i,name in enumerate(sorted(group.frames)):
        progress(i,2*len(group.frames))
        with group.original(name) as im:
            try:
                obs=tags.observations(detector,turns,np.asarray(im.convert("L")),reg,40)
            except cv.error as e:
                raise ValueError(f"Detector failed on {name}") from e
        for row in obs:
            k=row["tag_id"]
            key=row["label"]
            if key:
                item=plates.setdefault(key,dict(id=k,views={},status="Review"))
            issue=row["review"]
            if not issue:
                # OpenCV integer centres -> registration half-integer centres.
                corners=[[row[f"c{j}_{a}"]+.5 for a in "xy"] for j in range(4)]
                try:
                    uv=centre(group.frames[name].lens,corners)
                except ValueError as e:
                    issue=str(e)
            if issue:
                excluded.append(dict(photo=name,id=k,reason=issue))
            else:
                item["views"][name]=dict(pixel=uv,corners=corners,min_side_px=row["min_side_px"])
    progress(len(group.frames),2*len(group.frames))
    for key,item in plates.items():
        if key not in log["fixed"]:
            item.update(status="Identity only",reason="No documented fixed placement")
            continue
        try:
            reconstruct(group.frames,item,reg[item["id"]])
        except (ValueError,np.linalg.LinAlgError) as e:
            item.update(status="Review",reason=str(e))
    median=compare(plates,metric)
    group.verify(group.frames,lambda i,n: progress(n+i,2*n))
    group.verify([])
    return dict(plates=plates,excluded=excluded,median_m_per_unit=median,
                metric=metric,opencv=cv.__version__,registration=list(group.files.values()),
                originals=group.hashes,account=log)


def review(group,registry,log,deployment,metric,progress=lambda i,n: None):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}",deployment):
        raise ValueError("Supply the deployment ID used on all ten log rows")
    def evidence():
        return dict(registry=pp.sha(registry),log=pp.sha(log))
    before=evidence()
    result=scan(group,tags.registry(registry),tags.account(log,deployment),metric,progress)
    if evidence()!=before:
        raise ValueError("Plate records changed during review")
    return dict(result,deployment=deployment,records=before,synthetic=False)


def practice(progress=lambda i,n: None):
    """An independent synthetic scene with one deliberately enlarged plate."""
    codes=tags.reference(opencv())[2]
    frames,images={},{}
    for i,x in enumerate((-.09,0,.09,.15)):
        name=f"Example {i+1}"
        frames[name]=pp.Frame(pp.Lens((1280,720),1,(1000.,1000.,640.,360.)),np.eye(3),np.array([x,0.,0.]))
        img=images[name]=Image.new("RGB",(1280,720),"white")
        for k,size in enumerate((128,128,160),1):
            patch=Image.fromarray(codes[tags.label(k)]).resize((size,size),Image.Resampling.NEAREST)
            img.paste(patch,(640+260*(k-2)-round(2000*x)-size//2,360-size//2))
    class Example(pp.Photos):
        def original(self,name):
            return images[name].copy()
    group=Example(frames,{n:sha256(im.tobytes()).hexdigest() for n,im in images.items()})
    log=dict(fixed=list(map(tags.label,(1,2,3))),outstanding=[])
    reg={k:("measured",64,64,.1,64) for k in tags.IDS}
    return group,dict(scan(group,reg,log,True,progress),deployment="practice",synthetic=True)


def command(args,out,meta):
    from .__main__ import write
    if args.action=="practice":
        _,report=practice()
    else:
        ply=args.source.resolve(strict=True)
        component=args.component or ply.parent/"models"/ply.stem
        if any(out.is_relative_to(p.resolve()) for p in (ply.parent,args.photos,component)):
            raise ValueError("Keep reports outside the source and sparse reconstruction")
        group=pp.registered(ply,component,args.photos)
        report=review(group,args.registry,args.log,args.deployment,args.metric)
    out.mkdir(parents=True)
    write(out/"tag-review.json",report)
    meta.update(status="SYNTHETIC CHECK" if report["synthetic"] else "PLATE REVIEW",
                detected=len(report["plates"]),opencv=report["opencv"])
    for name,item in sorted(report["plates"].items()):
        print(name,item["status"],item.get("reason",""),item.get("m_per_unit",""))
    return 0

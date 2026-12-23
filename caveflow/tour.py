"""Lantern Hall. One synthetic site for local viewing, loop checks and export."""
import csv
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import numpy as np

from . import __version__, preview, processing, project, survey

LIMIT=.10
NAMES=("Gate","Bend","Fork","North","Gallery","Join","South","Basin","Exit")
LEGS=((0,1),(1,2),(2,3),(3,4),(4,5),(5,6),(6,2),(5,7),(7,8))


def floor(x,y):
    return -.14*x+.8*np.sin(x/5)+.22*np.sin(y*.9)


def passage(x):
    return 3.4*np.sin(x/6.2),2.3+7*np.exp(-((x-22)/8)**2)+.35*np.sin(1.6*x)


def surface():
    x,t=np.meshgrid(np.linspace(-1,45,158),np.linspace(-1,1,53))
    mid,width=passage(x)
    y=mid+width*t
    z=floor(x,y)-1.2+3*t**6+.11*np.sin(2.4*y+3*x)+.06*np.cos(6*y-x)
    # A deliberate blank between two surveyed routes. Never bridge it.
    keep=((x-22)/3.4)**2+((y+1.4)/2.3)**2>1
    ids=np.full(x.shape,-1)
    ids[keep]=np.arange(keep.sum())
    a,b,c,d=ids[:-1,:-1],ids[:-1,1:],ids[1:,1:],ids[1:,:-1]
    tris=np.stack([np.stack(q,axis=-1) for q in ((a,b,c),(a,c,d))]).reshape(-1,3)
    tone=.91+.07*np.cos(2*y+x)+.06*np.sin(x+4*y)+.04*np.cos(x*8)
    colours=np.stack([195+24*t,155+14*t,110-18*t],axis=-1)*tone[:,:,None]
    return preview.Scene(np.stack([x,y,z],axis=-1)[keep],colours[keep].clip(0,255).astype("u1"),
                         tris[tris.min(axis=1)>=0])


def shots(path,bad=False):
    x=np.array([0,7,14,19,25,30,22,37,44],float)
    y=passage(x)[0]
    y[3:5]=[4.,3.]
    y[6]=-6.4
    xyz=np.stack([x,y,floor(x,y)],axis=-1)
    with path.open("x",encoding="ascii",newline="") as f:
        w=csv.writer(f)
        w.writerow(["from","to","length_m","bearing_deg","inclination_deg"])
        for i,j in LEGS:
            dx,dy,dz=xyz[j]-xyz[i]
            if (i,j)==(6,2):
                dx+=.26 if bad else .04
            w.writerow([NAMES[i],NAMES[j],math.hypot(dx,dy,dz),
                        math.degrees(math.atan2(dx,dy))%360,math.degrees(math.atan2(dz,math.hypot(dx,dy)))])


def example(bad=False):
    with TemporaryDirectory() as temp:
        path=Path(temp)/"loop.csv"
        shots(path,bad)
        return survey.solve(path,LIMIT)


def write_surface(path,scene):
    with path.open("x",encoding="ascii") as f:
        print("ply","format ascii 1.0",f"element vertex {len(scene.xyz)}","property float x",
              "property float y","property float z","property uchar red","property uchar green",
              "property uchar blue",f"element face {len(scene.faces)}",
              "property list uchar int vertex_indices","end_header",sep="\n",file=f)
        np.savetxt(f,np.column_stack((scene.xyz,scene.rgb)),fmt="%.6f %.6f %.6f %d %d %d")
        np.savetxt(f,scene.faces,fmt="3 %d %d %d")


def build(folder,progress=lambda text:None):
    """Create an isolated sample with fresh inputs. Never change the open project."""
    folder=project.project_path(folder)
    folder.mkdir(parents=True,exist_ok=False)
    line,rock=folder/"Observations",folder/"Surface"
    line.mkdir()
    rock.mkdir()
    shots(line/"loop.csv")
    write_surface(rock/"hall.ply",surface())
    info=project.save(project.make(folder/"Project",[project.source("survey",line,"dry"),
                                                    project.source("ply",rock,"dry")]))
    state=processing.run(info,action="run",metric=True,limit=LIMIT,title="Lantern Hall - Synthetic example",
                         notify=lambda s,text:progress(text))
    if state["status"]!="Complete":
        raise ValueError(processing.describe(state))
    outputs={r["kind"]:Path(r["folder"])/"export" for r in state["rows"] if r["kind"] in ("surface","survey")}
    if set(outputs)!={"surface","survey"}:
        raise ValueError("Missing demonstration outputs")
    from . import web_view
    progress("Preparing the offline viewer…")
    web_view.export(preview.read_export(outputs["surface"]/"model.glb"),folder/"Lantern Hall.html",
                    "Lantern Hall · synthetic example",preview.read_export(outputs["survey"]/"model.glb"))
    return outputs


def check_bundle(root):
    """Exercise the extracted app with no source directory or external Python."""
    import tkinter as tk
    from . import doctor, launcher, tag_tri
    window=tk.Tk()
    window.withdraw()
    errors=[]
    window.report_callback_exception=lambda t,e,tb:errors.append(str(e))
    from time import monotonic,sleep
    try:
        app=launcher.Launcher(window)
        app.error=errors.append
        deadline=monotonic()+60
        while app.busy and monotonic()<deadline:
            window.update()
            sleep(.02)
        if app.busy or errors or not app.system["ready"]:
            raise RuntimeError(f"Startup failed {errors} {app.system}")
        for key in ("OpenCV","LZ4","SciPy"):
            ok,detail=doctor.package(key)
            if not ok:
                raise RuntimeError(key+" "+detail)
        app.demo_button.invoke()
        window.update()
        tour=app.tour
        tour.switch(1)
        tour.fault.invoke()
        window.update()
        if errors or str(tour.save["state"])!="disabled":
            raise RuntimeError(f"Loop guard failed {errors}")
        tour.fault.invoke()
        tour.switch(2)
        window.update()
        if errors or str(tour.save["state"])!="normal":
            raise RuntimeError(f"Cannot export {errors}")
        designer=tour.open("design","")
        window.update()
        if errors or not designer.d["sections"]:
            raise RuntimeError(f"Designer failed {errors}")
        designer.close()
        tour.close()
    finally:
        window.destroy()
    exports=build(root/"Lantern Hall")
    from . import design
    model=preview.read_export(exports["surface"]/"model.glb")
    draft=dict(design.start(model),title="Lantern Hall",author="CaveFlow",north="grid")
    proof=design.publish(model,draft,root/"Practice maps",confirmed=True)
    if len(proof["files"])!=2 or not (root/"Lantern Hall"/"Lantern Hall.html").is_file():
        raise ValueError("Missing presentation exports")
    for kind,path in exports.items():
        scene=preview.read_export(path/"model.glb")
        if (path/"map.pdf").read_bytes()[:5]!=b"%PDF-" or len(scene.xyz)<9:
            raise ValueError("Incomplete standalone export")
        if kind=="survey" and len(scene.lines)!=len(LEGS):
            raise ValueError("Incorrect station count")
        if kind=="surface" and len(scene.faces)!=len(surface().faces):
            raise ValueError("Incorrect surface topology")
    if tag_tri.practice()[1]["plates"]["OE-003"]["status"]!="Review scale":
        raise ValueError("Missing plate warning")
    (root/"verified.json").write_text(json.dumps(dict(version=__version__,frozen=bool(getattr(sys,"frozen",False)),
        tk=tk.TkVersion,stations=len(NAMES),exports=sorted(exports),plate="Review scale")),encoding="utf8")

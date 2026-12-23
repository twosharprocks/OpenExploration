"""Local A2 drafts. A draft describes a view, never an alignment operation."""
from hashlib import sha256
import json
import math
from pathlib import Path

import numpy as np

from . import profiles

STYLES=("portrait","landscape","cegsa-printable","soggy-wombats")
NORTH=("approximate","grid","magnetic","true")
FORMAT="caveflow-design-1"


def identity(scene):
    scene.validate()
    h=sha256()
    for a,dtype in ((scene.xyz,"<f8"),(scene.faces,"<i8"),(scene.rgb,"u1"),(scene.lines,"<i8")):
        if a is None:
            h.update(b"-")
        else:
            h.update(str(a.shape).encode())
            for start in range(0,len(a),50000):
                h.update(np.ascontiguousarray(a[start:start+50000],dtype=dtype))
    return h.hexdigest()


def section(scene,axis,at):
    across=scene.xyz[:,1-axis]
    s=profiles.cut(scene.xyz,axis,at,(across.min(),across.max()),faces=scene.faces)
    if len(s)<2 or np.ptp(s.reshape(-1,2),axis=0).min()<=0:
        raise ValueError("Too little cross-section detail here. Try another position.")
    return s


def start(scene):
    return dict(format=FORMAT,model=identity(scene),title="Cave model",author="",style="portrait",
                north="approximate",pins=[],sections=[dict(axis=a,at_m=b) for a,b,_ in
                profiles.suggest(scene.xyz,scene.faces)] if scene.lines is None else [])


def _text(v,n):
    if type(v)!=str or not v.strip() or not v.isprintable() or len(v)>n:
        raise ValueError(f"Use printable text of 1 to {n} characters")
    return v.strip()


def _number(v):
    if type(v) not in (int,float) or not -1e10<v<1e10 or not math.isfinite(v):
        raise ValueError("Invalid map position")
    return float(v)


def pin(scene,x,y,name):
    x,y=_number(x),_number(y)
    lo,hi=scene.xyz[:,:2].min(0),scene.xyz[:,:2].max(0)
    if not (lo[0]<=x<=hi[0] and lo[1]<=y<=hi[1]):
        raise ValueError("Place the label inside the model bounds")
    right=x>(lo[0]+hi[0])*.5
    return dict(text=_text(name,26),en_m=[x,y],right=bool(right),
                offset_mm=[-15 if right else 15,12 if y>(lo[1]+hi[1])*.5 else -12])


def validate(scene,d):
    if (type(d)!=dict or set(d)!={"format","model","title","author","style","north","sections","pins"}
            or d["format"]!=FORMAT or d["model"]!=identity(scene)):
        raise ValueError("Select an unmodified CaveFlow design for this same model")
    if scene.lines is not None:
        raise ValueError("Use a surface or cloud to cut sections. Survey lines support HTML only.")
    if d["north"] not in NORTH or d["style"] not in STYLES:
        raise ValueError("Choose a map style and north reference")
    if type(d["sections"])!=list or not 1<=len(d["sections"])<=4:
        raise ValueError("Choose one to four sections")
    if type(d["pins"])!=list or len(d["pins"])>12:
        raise ValueError("Use up to twelve labels")
    result=dict(d,title=_text(d["title"],70),author=_text(d["author"],60),sections=[],pins=[])
    for row in d["sections"]:
        if type(row)!=dict or set(row)!={"axis","at_m"} or type(row["axis"])!=int or row["axis"] not in (0,1):
            raise ValueError("Invalid section")
        axis,at=row["axis"],_number(row["at_m"])
        section(scene,axis,at)
        if row in result["sections"]:
            raise ValueError("Choose distinct cuts")
        result["sections"].append(dict(axis=axis,at_m=at))
    for p in d["pins"]:
        if type(p)!=dict or type(p.get("en_m"))!=list or len(p["en_m"])!=2 or "text" not in p:
            raise ValueError("Invalid plan label")
        clean=pin(scene,*p["en_m"],p["text"])
        if clean!=p:
            raise ValueError("Unexpected label settings")
        result["pins"].append(clean)
    return result


def read(scene,path):
    with Path(path).open("rb") as f:
        blob=f.read(65537)
    if len(blob)>65536:
        raise ValueError("Choose a small CaveFlow design file")
    return validate(scene,json.loads(blob))


def write(path,d):
    with Path(path).open("x",encoding="utf8") as f:
        json.dump(d,f,indent=2,allow_nan=False)


def audit(scene):
    """Document topology for review. A boundary can be a real opening."""
    result=dict(vertices=len(scene.xyz),colours=scene.rgb is not None,
                spans_m=np.ptp(scene.xyz.astype(float),axis=0).tolist())
    if scene.faces is None:
        return dict(result,geometry="cloud",triangles=0)
    n=len(scene.xyz)
    f=np.asarray(scene.faces)
    if (f.ndim!=2 or f.shape[1]!=3 or not len(f) or f.dtype.kind not in "ui"
            or f.min()<0 or f.max()>=n):
        raise ValueError("Check mesh indices")
    # Compact undirected edge IDs avoid a Python dictionary per triangle.
    codes=np.empty((len(f),3),dtype=np.int64)
    for i in range(3):
        a,b=f[:,i].astype(np.int64),f[:,(i+1)%3].astype(np.int64)
        codes[:,i]=np.minimum(a,b)*n+np.maximum(a,b)
    _,counts=np.unique(codes,return_counts=True)
    return dict(result,geometry="mesh",triangles=len(f),
                boundary_edges=int((counts==1).sum()),edges_over_two_faces=int((counts>2).sum()))


def publish(scene,d,out,*,confirmed=False):
    """A saved design never grants metric confirmation or selects files to read."""
    from . import editions
    if confirmed is not True:
        raise ValueError("Confirm metres, Z up and +Y north for this surface")
    clean=validate(scene,d)
    geometry=audit(scene)
    out=Path(out)
    out.mkdir(exist_ok=False)
    write(out/"design.json",clean)
    result=editions.render(out/"design.json",out,(scene.xyz,scene.rgb,scene.faces))
    result.update(model=clean["model"],geometry=geometry,
                  bounds_m=[scene.xyz.min(0).tolist(),scene.xyz.max(0).tolist()])
    write(out/"proof.json",result)
    return result

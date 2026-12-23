"""Run with Blender in background factory mode on trusted local meshes only."""
import json
import sys
import hashlib
from pathlib import Path
import bpy
import numpy as np


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def load_mesh(path, transform=None):
    if path.suffix.lower()==".blend":
        raise ValueError("Use a PLY for each candidate")
    bpy.ops.wm.ply_import(filepath=str(path),forward_axis="Y",up_axis="Z",import_colors="SRGB")
    obj=bpy.context.object
    if transform:
        r=np.asarray(transform["rotation"])
        s=float(transform["scale"])
        if s<=0 or not np.allclose(r.T@r,np.eye(3)) or not np.isclose(np.linalg.det(r),1):
            raise ValueError("Expected proper row rotation and positive scale")
        xyz=np.empty(len(obj.data.vertices)*3,"f")
        obj.data.vertices.foreach_get("co",xyz)
        xyz=(xyz.reshape(-1,3) @ r)*s+transform["offset"]
        obj.data.vertices.foreach_set("co",xyz.astype("f").ravel())
        obj.data.update()
        bpy.context.view_layer.update()
    return obj


def arrays(o):
    if (not np.allclose(o.matrix_world,np.eye(4)) or o.modifiers or o.data.shape_keys
            or len(o.data.loops)!=3*len(o.data.polygons) or not len(o.data.polygons)):
        raise ValueError("Use plain triangles with transforms applied")
    me=o.data
    xyz=np.empty(len(me.vertices)*3,"f")
    me.vertices.foreach_get("co",xyz)
    ix=np.empty(len(me.loops),"i")
    me.loops.foreach_get("vertex_index",ix)
    return xyz.reshape(-1,3),ix.reshape(-1,3)


def sample(data,centre,radius,count,seed):
    xyz,faces=data
    ids,areas=[],[]
    for start in range(0,len(faces),150000):
        tri=xyz[faces[start:start+150000]]
        mask=((tri.max(1)>=centre-radius)&(tri.min(1)<=centre+radius)).all(1)
        if mask.any():
            t=tri[mask]
            ids.append(np.flatnonzero(mask)+start)
            areas.append(np.linalg.norm(np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0]),axis=1)*.5)
    if not ids:
        raise ValueError("Empty sampling window")
    ids=np.concatenate(ids)
    weights=np.concatenate(areas).astype(float)
    random=np.random.default_rng(seed)
    pts=[]
    n=0
    for _ in range(50):
        tri=xyz[faces[random.choice(ids,count,p=weights/weights.sum())]]
        hits=(tri*random.dirichlet([1.,1.,1.],count)[:,:,None]).sum(1)
        pts.append(hits[np.linalg.norm(hits-centre,axis=1)<=radius])
        n+=len(pts[-1])
        if n>=count:
            return np.vstack(pts)[:count]
    raise ValueError("Insufficient area in sphere")


def distances(points,obj):
    values=[]
    for x in points:
        hit,y,_,_=obj.closest_point_on_mesh(x,distance=1e4)
        if not hit:
            raise ValueError("No reference hit")
        values.append(np.linalg.norm(np.array(y)-x))
    return np.asarray(values)


def summary(d):
    return dict(n=len(d),median_m=float(np.median(d)),p95_m=float(np.percentile(d,95)),
                within_10cm=float((d<=.1).mean()),within_25cm=float((d<=.25).mean()),
                within_50cm=float((d<=.5).mean()))


def main(config,destination):
    if destination.exists():
        raise ValueError("Choose a fresh output")
    spec=json.loads(config.read_text(encoding="utf8"))
    refpath=(config.parent/spec["reference"]).resolve()
    if refpath.suffix.lower()==".blend":
        bpy.ops.wm.open_mainfile(filepath=str(refpath),load_ui=False,use_scripts=False)
        ref=bpy.data.objects[spec["object"]]
    else:
        ref=load_mesh(refpath)
    refdata=arrays(ref)
    if len(refdata[1])!=spec["reference_triangles"]:
        raise ValueError("Reference triangle count changed")
    destination.mkdir(parents=True)
    results=dict(reference_sha256=sha(refpath),config_sha256=sha(config),
                 blender=bpy.app.version_string,regions={})
    frozen={}
    for key,region in spec["regions"].items():
        c=np.asarray(region["centre"])
        r=float(region["radius"])
        pts=sample(refdata,c,r,spec["samples"],spec["seed"])
        result={}
        retained=dict(reference_points=pts)
        for name,entry in region["models"].items():
            path=(config.parent/entry["file"]).resolve()
            cachekey=(path,json.dumps(entry.get("transform")))
            if cachekey not in frozen:
                frozen[cachekey]=load_mesh(path,entry.get("transform"))
            obj=frozen[cachekey]
            data=arrays(obj)
            draw=sample(data,c,r,spec["samples"],spec["seed"]+1)
            fwd=distances(draw,ref)
            rev=distances(pts,obj)
            result[name]=dict(sha256=sha(path),vertices=len(data[0]),triangles=len(data[1]),
                              to_reference=summary(fwd),from_reference=summary(rev))
            print(key,name,result[name],flush=True)
            retained[name+"_forward"]=fwd
            retained[name+"_samples"]=draw
            retained[name+"_reverse"]=rev
        results["regions"][key]=result
        if not key.isalnum():
            raise ValueError("Use alphanumeric region IDs")
        np.savez_compressed(destination/(key+".npz"),**retained)
    with (destination/"comparison.json").open("x") as f:
        json.dump(results,f,indent=2)


if __name__=="__main__":
    main(*(Path(p).resolve() for p in sys.argv[sys.argv.index("--")+1:]))

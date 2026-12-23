"""Screen additive coverage patches. Inputs and the registered frame stay fixed."""
from pathlib import Path
import argparse
import json
import numpy as np
from .__main__ import sha, write
from .model import read_ply, glb
from .whole import HEADER, oriented, voxel
from .depth_bank import command
from .surface_guard import measure, save_mesh
from .recovery import depth_map, project


def read(path):
    return json.loads(path.read_bytes())


def owner(trial):
    import pycolmap
    from scipy.spatial import cKDTree
    frame = read(trial/"merged/merge.json")["transform"]
    plan = read(trial/"plan/sections.json")
    labels = {n:g["id"] for g in plan["sections"] for n in g["core"]}
    rec = pycolmap.Reconstruction(trial/"bank/sparse")
    images = [rec.images[i] for i in sorted(rec.reg_image_ids())]
    centers = np.asarray([im.projection_center() for im in images])
    centers = centers@frame["rotation"]*frame["scale"]+frame["offset"]
    index = cKDTree(centers)
    names = np.array([labels[im.name] for im in images])
    def regions(x):
        d,i = index.query(x,workers=4)
        return np.where(d<=3,names[i],"")
    return regions


def cluster_filter(faces,area,touch,min_area=.01):
    """Keep edge-connected patches with support on the existing rim."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    if not len(faces):
        return np.zeros(0,bool)
    edges = np.sort(faces[:,[[0,1],[1,2],[2,0]]].reshape(-1,2),axis=1)
    keys = edges[:,0].astype(np.int64)*(int(faces.max())+1)+edges[:,1]
    order = keys.argsort()
    same = np.diff(keys[order])==0
    i,j = order[:-1][same]//3,order[1:][same]//3
    graph = coo_matrix((np.ones(len(i)),(i,j)),shape=(len(faces),)*2)
    _,lab = connected_components(graph,directed=False)
    return (np.bincount(lab,weights=area)[lab]>=min_area)&(np.bincount(lab,weights=touch)[lab]>=2)


def votes(x, bank, transform, skip=(), distance=4., tolerance=.045):
    """Compare face centres to measured depths, count views and angular spread."""
    import pycolmap
    from scipy.spatial import cKDTree
    s = transform["scale"]
    points = (x-transform["offset"])@np.asarray(transform["rotation"]).T/s
    tree = cKDTree(points)
    maps = read(bank/"bank.json")
    rec = pycolmap.Reconstruction(bank/"sparse")
    hit = np.zeros(len(x),np.int32)
    veto = np.zeros_like(hit)
    first = np.zeros_like(points)
    span = np.zeros(len(x))
    for i in sorted(rec.reg_image_ids()):
        im = rec.images[i]
        if im.name in skip:
            continue
        center = im.projection_center()
        ids = np.asarray(tree.query_ball_point(center,distance/s),int)
        if not len(ids):
            continue
        cam = im.camera
        if cam.model.name!="PINHOLE":
            raise ValueError("Expected undistorted cameras")
        sel,uv,z = project(points[ids],im.cam_from_world().matrix(),cam.params,[cam.width,cam.height])
        if not len(sel):
            continue
        path = bank/"stereo/depth_maps"/(im.name+".photometric.bin")
        if not path.resolve().is_relative_to(bank.resolve()):
            raise ValueError("External depth input")
        dep = depth_map(path,maps["maps"][im.name][0])
        if dep.shape!=(cam.height,cam.width):
            raise ValueError("Depth dimensions changed")
        a,b = uv.T
        obs = np.stack([dep[b+v,a+u] for u,v in [(0,0),(-1,0),(1,0),(0,-1),(0,1)]])
        valid = (obs>0)&np.isfinite(obs)
        delta = (obs-z)*s
        # A deeper observation at the same pixel can contradict a proposed surface.
        veto[ids[sel[((delta>.10)&valid).sum(0)>=4]]] += 1
        j = ids[sel[((abs(delta)<=tolerance)&valid).sum(0)>=2]]
        rays = center-points[j]
        rays /= np.linalg.norm(rays,axis=1)[:,None]
        fresh = hit[j]==0
        first[j[fresh]] = rays[fresh]
        angle = np.degrees(np.arccos(np.clip((rays*first[j]).sum(1),-1,1)))
        span[j] = np.maximum(span[j],np.minimum(angle,180-angle))
        hit[j] += 1
    return hit,veto,span


def supported(hit,veto,angle,other,conflict):
    return ((hit>=3)&(angle>=3)&(other>=1)&
            (veto+conflict<=np.maximum(1,(hit+other)//3)))


def review(distances, before, patch, test, intersections=0):
    """Screen *additions* against a fixed reference, never the diluted total."""
    if (not len(distances) or not len(before) or patch.shape!=before.shape or
            test.shape!=before.shape or test.dtype!=bool or not test.any() or
            any(a.ndim!=1 or not np.isfinite(a).all() or a.min()<0 for a in
                (distances,before,patch))):
        raise ValueError("Invalid comparison or missing held-out samples")
    median,p90 = np.quantile(distances,[.5,.9])
    gain = (before>.10)&(patch<=.10)
    checked = int((gain&test).sum())
    passed = median<=.04 and p90<=.10 and checked>=1 and intersections==0
    return dict(median_m=float(median),p90_m=float(p90),gain=int(gain.sum()),
                held_gain=checked,intersections=int(intersections),passed=bool(passed))


def get_mesh(path):
    return read_ply(path,max_vertices=6000000,max_faces=12000000)


def checked(trial,work):
    baseline = read(trial/"model/surface.json")
    merge = read(trial/"merged/merge.json")
    selection = read(work/"views.json")
    if (baseline["source"]!=sha(trial/"merged/merge.json") or
            merge["cloud"]!=sha(trial/"merged/merged.ply") or
            merge["transform"]!=selection["transform"] or
            selection["bank"]!=sha(trial/"bank/bank.json") or
            not read(trial/"merged/overlap.json")["connected"]):
        raise ValueError("Changed frame, evidence or baseline")
    for name in ("candidate.ply","supported.ply","keep.npy"):
        if sha(trial/"model"/name)!=baseline["outputs"][name]:
            raise ValueError("Changed baseline file "+name)
    return baseline,merge,selection


def verify_poses(trial,work,selection):
    import pycolmap
    names = {n for row in selection["groups"].values() for n in row["views"]}
    new = pycolmap.Reconstruction(work/"high/sparse")
    old = pycolmap.Reconstruction(trial/"bank/sparse")
    if names!={new.images[i].name for i in new.reg_image_ids()}:
        raise ValueError("Missing stereo views")
    for n in names:
        p = new.find_image_with_name(n).cam_from_world().matrix()
        q = old.find_image_with_name(n).cam_from_world().matrix()
        if not np.allclose(p,q,atol=1e-10,rtol=0):
            raise ValueError("Changed pose: "+n)
    return names


def prepare(trial,work,out,exe,reserve):
    from scipy.spatial import cKDTree
    meta,merge,selection = checked(trial,work)
    names = verify_poses(trial,work,selection)
    frame = merge["transform"]
    a = oriented(work/"fused.ply")
    a = a[np.linalg.norm(a["normal"],axis=1)>.5]
    a["xyz"] = a["xyz"]@frame["rotation"]*frame["scale"]+frame["offset"]
    a["normal"] = a["normal"]@frame["rotation"]
    a = voxel(a,.023)
    a = a[cKDTree(a["xyz"]).query(a["xyz"],k=6,workers=4)[0][:,-1]<.069]
    out.mkdir(parents=True)
    with (out/"dense.ply").open("xb") as f:
        f.write(HEADER.format(len(a)).encode("ascii"))
        a.tofile(f)
    write(out/"dense.json",dict(fused=sha(work/"fused.ply"),points=len(a),
          dense=sha(out/"dense.ply"),poses=len(names),frame=frame))
    command(exe,out/"poisson.log",reserve,"poisson_mesher",input_path=out/"dense.ply",
            output_path=out/"local.ply",**{"PoissonMeshing.depth":10,
            "PoissonMeshing.trim":6,"PoissonMeshing.num_threads":4})

def evidence(trial,work,out):
    """Test screened-out faces first, then look outside the original mesh."""
    from scipy.spatial import cKDTree
    meta,merge,selection = checked(trial,work)
    names = verify_poses(trial,work,selection)
    regions = owner(trial)
    frame = merge["transform"]
    groups = list(selection["groups"])
    if read(out/"dense.json")["dense"]!=sha(out/"dense.ply"):
        raise ValueError("Changed recovery cloud")
    high = oriented(out/"dense.ply")
    old = oriented(trial/"merged/merged.ply")
    cloud = np.concatenate([old["xyz"],high["xyz"]])
    tree = cKDTree(high["xyz"])
    mask = np.load(trial/"model/keep.npy")
    base,_,faces = get_mesh(trial/"model/candidate.ply")
    accepted = []
    for mode in ("rim","local"):
        if mode=="rim":
            v,f = base,faces
            ids = np.flatnonzero(~mask)
        else:
            v,_,f = get_mesh(out/"local.ply")
            ids = np.arange(len(f))
        ctr = v[f[ids]].mean(1)
        labels = regions(ctr)
        dist,nearest = tree.query(ctr,workers=4)
        possible = np.isin(labels,groups)&(dist<.04)
        ids,labels,nearest = ids[possible],labels[possible],nearest[possible]
        tri = v[f[ids]]
        n = np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
        agree = (n*high["normal"][nearest]).sum(1)>.55*np.linalg.norm(n,axis=1)
        worst,edge,area = measure(v,f[ids],cloud if mode=="rim" else high["xyz"],1,4)
        valid = agree&(worst<=meta["tolerance"])&(edge<=meta["max_edge"])&(area>0)
        ids,labels,area = ids[valid],labels[valid],area[valid]
        if mode=="rim":
            # Only edge contacts count for reusing the original triangle topology.
            def keys(triangles):
                edges = np.sort(triangles[:,[[0,1],[1,2],[2,0]]],axis=2)
                return edges[:,:,0].astype(np.int64)*len(base)+edges[:,:,1]
            touch = np.isin(keys(f[ids]),keys(f[mask])).any(1)
        else:
            # Do not overlay the existing surface or any accepted rim extension.
            existing = base[faces[np.r_[np.flatnonzero(mask),accepted[0]]]]
            near = cKDTree(np.vstack([existing.mean(1),existing.reshape(-1,3)[::3],
                    ((existing+existing[:,[1,2,0]])*.5).reshape(-1,3)]))
            distance = near.query(v,workers=4,distance_upper_bound=.10)[0]
            closest = distance[f[ids]].min(1)
            # Also reject crossing faces even where a long edge clears both ends.
            valid = (closest>.029)&(edge[valid]<.083)
            ids,labels,area = ids[valid],labels[valid],area[valid]
            touch = closest[valid]<.064
        ctr = v[f[ids]].mean(1)
        print(mode,"checking",len(ids),"faces",flush=True)
        hit,veto,angle = votes(ctr,work/"high",frame)
        other,conflict,_ = votes(ctr,trial/"bank",frame,skip=names)
        match = supported(hit,veto,angle,other,conflict)
        keep = np.zeros(len(ids),bool)
        for k in groups:
            idx = np.flatnonzero((labels==k)&match)
            keep[idx] = cluster_filter(f[ids[idx]],area[idx],touch[idx])
            print(k,"tests",int((labels==k).sum()),"voted",len(idx),"anchored",keep[idx].sum(),
                  "m2",round(float(area[idx][keep[idx]].sum()),4),flush=True)
        with (out/(mode+".npz")).open("xb") as stream:
            np.savez_compressed(stream,ids=ids,labels=labels,area=area,touch=touch,hit=hit,
                                veto=veto,angle=angle,other=other,conflict=conflict,keep=keep)
        accepted.append(ids[keep])
    write(out/"evidence.json",dict(selection=sha(work/"views.json"),baseline=meta["outputs"]["supported.ply"],
          local=sha(out/"local.ply"),code=sha(Path(__file__)),rim=sha(out/"rim.npz"),
          patches=sha(out/"local.npz"),depth=sha(work/"high/bank.json"),frame=frame))

def patches(trial,out):
    info = read(out/"evidence.json")
    if (sha(out/"rim.npz")!=info["rim"] or
            ("local" in info and (sha(out/"local.ply")!=info["local"] or
                                   sha(out/"local.npz")!=info["patches"]))):
        raise ValueError("Patch evidence changed")
    for mode,path in [("rim",trial/"model/candidate.ply"),("local",out/"local.ply")]:
        if mode not in info:
            continue
        v,c,f = get_mesh(path)
        with np.load(out/(mode+".npz")) as z:
            for group in sorted(set(z["labels"])):
                ids = np.flatnonzero(z["keep"]&(z["labels"]==group))
                if len(ids):
                    yield str(group)+"-"+mode, v,c,f[z["ids"][ids]],float(z["area"][ids].sum())


def export_patches(trial,out):
    dest = out/"patches"
    dest.mkdir()
    manifest = {}
    for name,v,c,f,area in patches(trial,out):
        path = dest/(name+".ply")
        save_mesh(path,v,c,f)
        manifest[name] = dict(faces=len(f),area_m2=area,sha256=sha(path))
    write(dest/"index.json",manifest)


def apply(trial,work,out,dest,allowed):
    baseline,merge,_ = checked(trial,work)
    info = read(out/"evidence.json")
    if (info["baseline"]!=baseline["outputs"]["supported.ply"] or
            info["frame"]!=merge["transform"] or info["selection"]!=sha(work/"views.json")):
        raise ValueError("Patch frame or source changed")
    if not allowed:
        raise ValueError("No validated patch groups")
    v,c,f = get_mesh(trial/"model/supported.ply")
    used = np.unique(get_mesh(trial/"model/candidate.ply")[2][np.load(trial/"model/keep.npy")])
    if len(used)!=len(v):
        raise ValueError("Original index mismatch")
    xyz,rgb,faces = [v],[c],[f]
    report = {}
    count = len(v)
    for name,src,col,tri,area in patches(trial,out):
        if name not in allowed:
            continue
        # Reuse original indices on the rim, even across recovered groups.
        if name.endswith("-rim"):
            if not np.array_equal(src[used],v) or not np.array_equal(col[used],c):
                raise ValueError("Source geometry changed")
            if len(xyz)==1:
                mapping = np.full(len(src),-1,dtype=np.int64)
                mapping[used] = np.arange(len(used))
        else:
            mapping = np.full(len(src),-1,dtype=np.int64)
        k = np.unique(tri)
        k = k[mapping[k]<0]
        mapping[k] = np.arange(len(k))+count
        count += len(k)
        xyz.append(src[k])
        rgb.append(col[k])
        faces.append(mapping[tri])
        report[name] = dict(area_m2=area,faces=len(tri))
    if set(report)!=set(allowed):
        raise ValueError("Unknown patch")
    dest.mkdir(parents=True)
    xyz,rgb,faces = map(np.concatenate,(xyz,rgb,faces))
    save_mesh(dest/"supported.ply",xyz,rgb,faces)
    a,b,d = get_mesh(dest/"supported.ply")
    if any(not np.array_equal(old,new[:len(old)]) for old,new in [(v,a),(c,b),(f,d)]):
        raise ValueError("Baseline not preserved")
    glb(dest/"surface.glb",a,b,d,4)
    write(dest/"surface.json",dict(frame=info["frame"],baseline=info["baseline"],
          old_faces=len(f),original_vertices=len(v),added=report,vertices=len(a),faces=len(d),
          area_m2=baseline["area_m2"]+sum(p["area_m2"] for p in report.values()),
          evidence=sha(out/"evidence.json"),outputs={p.name:sha(p) for p in dest.iterdir()}))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("trial","work","out"):
        p.add_argument(k,type=Path)
    p.add_argument("--colmap",default="colmap")
    p.add_argument("--reserve-gib",type=float,default=50)
    p.add_argument("--apply",type=Path)
    p.add_argument("--accepted",nargs="+")
    from .storage import parse_paths
    a = parse_paths(p, writes="out apply")
    trial,work,out = (v.resolve() for v in (a.trial,a.work,a.out))
    if a.apply:
        apply(trial,work,out,a.apply,a.accepted)
        return
    if out.exists() or a.accepted:
        p.error("Use a new output directory, or specify both --apply and --accepted")
    prepare(trial,work,out,a.colmap,a.reserve_gib)
    evidence(trial,work,out)
    export_patches(trial,out)


if __name__=="__main__":
    main()

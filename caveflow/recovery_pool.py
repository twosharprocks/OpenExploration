"""Recover anchored faces using full-resolution fused observations before thinning."""
from pathlib import Path
import argparse
import json
import numpy as np
from .__main__ import sha, write
from .whole import oriented
from .recovery_mesh import (checked,read,get_mesh,cluster_filter,export_patches,
                            verify_poses,review,apply)
from .recovery_rim import probes
from .coverage_stop import DEFAULT_MIN_IMPROVEMENT_PCT, decision, threshold


def support(group_points, transform, paths, tolerance):
    """Query original observations in native units, never count tile copies as votes."""
    from scipy.spatial import cKDTree
    scale=transform["scale"]
    points=(group_points.reshape(-1,3)-transform["offset"])@np.asarray(transform["rotation"]).T/scale
    lo,hi=points.min(0)-tolerance/scale,points.max(0)+tolerance/scale
    dist=np.full(len(points),np.inf)
    for i,path in enumerate(paths):
        if i==len(paths)-1:
            before=dist.copy()
        cloud=oriented(path)
        x=cloud["xyz"]
        use=((x>=lo)&(x<=hi)).all(1)&(np.linalg.norm(cloud["normal"],axis=1)>.5)
        if use.any():
            found=cKDTree(x[use]).query(points,workers=4,distance_upper_bound=tolerance/scale)[0]
            dist=np.minimum(dist,found*scale)
    return before.reshape(-1,7),dist.reshape(-1,7)


def select(distances,high,other,centres,tolerance):
    # Original fusion already required three supporting pixels. Reject free-space
    # contradictions from the disjoint view sets, even beside a supported edge.
    hit,veto,_=high[:,centres]
    seen,conflict,_=other[:,centres]
    return ((distances<=tolerance).all(1)&((veto+conflict)<=np.maximum(1,hit+seen)))


def pool(trial,work,direct,out):
    meta,merge,selection=checked(trial,work)
    verify_poses(trial,work,selection)
    info=read(direct/"evidence.json")
    if (sha(direct/"rim.npz")!=info["rim"] or info["frame"]!=merge["transform"] or
        info["baseline"]!=meta["outputs"]["supported.ply"] or
        info["selection"]!=sha(work/"views.json") or info["depth"]!=sha(work/"high/bank.json") or
        sha(trial/"merged/overlap.json")!=merge["overlap"]):
        raise ValueError("Changed direct evidence or baseline")
    paths=[]
    for name,rec in read(trial/"merged/overlap.json")["tiles"].items():
        if not name.isalnum():
            raise ValueError("Invalid tile name")
        tile=trial/"tiles"/name
        if sha(tile/"run.json")!=rec["run"] or read(tile/"run.json")["cloud"]!=sha(tile/"fused.ply"):
            raise ValueError("Changed fusion tile "+name)
        paths.append(tile/"fused.ply")
    paths.append(work/"fused.ply")
    fused=sha(paths[-1])
    with np.load(direct/"rim.npz") as src:
        z=dict(src)
    v,_,f=get_mesh(trial/"model/candidate.ply")
    pts,edge,area=probes(v,f[z["ids"]])
    if (edge>meta["max_edge"]).any() or not np.allclose(area,z["area"]):
        raise ValueError("Wrong face selection")
    out.mkdir(parents=True)
    keep=np.zeros(len(area),bool)
    report={}
    for name in selection["groups"]:
        if not name.isalnum():
            raise ValueError("Invalid section")
        ix=np.flatnonzero(z["labels"]==name)
        if not len(ix):
            report[name]=dict(faces=0)
            continue
        before,dist=support(pts[ix],merge["transform"],paths,meta["tolerance"])
        ok=select(dist,z["high"],z["other"],z["idx"][ix,-1],meta["tolerance"])
        idx=ix[ok]
        keep[idx]=cluster_filter(f[z["ids"][idx]],area[idx],z["rim"][idx])
        file=out/(name+".npz")
        with file.open("xb") as stream:
            np.savez_compressed(stream,ix=ix,before=before,dist=dist)
        report[name]=dict(faces=int(keep[ix].sum()),proof=sha(file),
            needed_new_depth=int((keep[ix]&(before.max(1)>meta["tolerance"])).sum()))
    with (out/"rim.npz").open("xb") as stream:
        np.savez(stream,ids=z["ids"],area=area,labels=z["labels"],keep=keep)
    if fused!=sha(paths[-1]):
        raise ValueError("Changed fusion input")
    info.update(rim=sha(out/"rim.npz"),source=sha(direct/"evidence.json"),
                code=sha(Path(__file__)),support=report,fused=fused)
    write(out/"evidence.json",info)
    export_patches(trial,out)
    print(report)


def assess(trial,work,out,checks,dest,min_improvement_pct=DEFAULT_MIN_IMPROVEMENT_PCT):
    """Checks are independently measured, per-patch, in the unchanged metric frame."""
    index=read(out/"patches/index.json")
    limit=threshold(min_improvement_pct)
    samples={}
    sections={s:dict(continue_refinement=False,reason="no_patch",min_improvement_pct=limit)
              for s in read(work/"views.json")["groups"]}
    assessments={}
    for name,m in index.items():
        if not name.replace("-","").isalnum():
            raise ValueError("Invalid patch name")
        file=checks/(name+".npz")
        with np.load(file,allow_pickle=False) as z:
            if (str(z["mesh"])!=m["sha256"] or sha(out/"patches"/(name+".ply"))!=m["sha256"]
                    or str(z["baseline"])!=read(out/"evidence.json")["baseline"]):
                raise ValueError("Wrong comparison target")
            if len(z["forward"])<1000:
                raise ValueError("Too few area-weighted checks")
            assessments[name]=review(z["forward"],z["before"],z["reverse"],z["test"],int(z["intersections"]))
            assessments[name]["validation"]=sha(file)
            section=name.rsplit("-",1)[0]
            if section not in sections:
                raise ValueError("Unplanned recovery section")
            if section not in samples:
                samples[section]=[z["before"],z["before"].copy(),z["test"],False]
            before,after,test,_=samples[section]
            if not np.array_equal(z["before"],before) or not np.array_equal(z["test"],test):
                raise ValueError("Patches require the same reference samples and split")
            if assessments[name]["passed"]:
                np.minimum(after,z["reverse"],out=after)
                samples[section][3]=True
    for section,(before,after,_,passed) in samples.items():
        sections[section]=decision(before,after,passed,limit)
    accepted=[k for k,v in assessments.items() if v["passed"]]
    print(json.dumps(assessments,indent=2))
    if accepted:
        apply(trial,work,out,dest,accepted)
    else:
        dest.mkdir(parents=True)
    write(dest/"decision.json",dict(groups=assessments,accepted=accepted,sections=sections,
                                   bank=sha(trial/"bank/bank.json")))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for k in ("trial","work","out"):
        parser.add_argument(k,type=Path)
    parser.add_argument("--direct",type=Path)
    parser.add_argument("--assess",type=Path,nargs=2,metavar=("CHECKS","DEST"))
    parser.add_argument("--min-improvement-pct",type=threshold,default=DEFAULT_MIN_IMPROVEMENT_PCT)
    from .storage import parse_paths
    args=parse_paths(parser)
    if args.assess and not args.direct:
        assess(args.trial,args.work,args.out,*args.assess,args.min_improvement_pct)
    elif args.direct and not args.assess:
        pool(args.trial,args.work,args.direct,args.out)
    else:
        parser.error("Specify --direct or --assess")

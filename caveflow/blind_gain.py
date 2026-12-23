"""Measure possible new coverage separately from the held-out shape test."""
from pathlib import Path
import argparse
import numpy as np
from .photo_audit import measure
from .refine_evidence import require
from .recovery_mesh import read,sha,write
from .blind_surface import verify,RULES


def novelty(dist,baseline,status,area):
    """Two measurements must agree off the current mesh to count as a possible gain."""
    require(dist.ndim==2 and baseline.shape==(2,)+dist.shape and status.shape==area.shape==(len(dist),)
            and all(np.isfinite(x).all() and (x>=0).all() for x in (dist,baseline,area)),
            'Invalid paired observations')
    outside=baseline>RULES['p90_m']
    paired=outside.all(axis=0)&(dist<=RULES['median_m'])&(status[:,None]=='confirmed')
    return dict(tested=int(dist.size),outside_a=int(outside[0].sum()),outside_b=int(outside[1].sum()),
                paired_new=int(paired.sum()),potential_m2=float(area@paired.mean(axis=1)),
                action='review_topology' if paired.any() else 'no_supported_extension')


def run(split,locked,check,baseline,out,blender):
    import shutil
    require(not out.exists() and not any(out.resolve().is_relative_to(p.resolve())
            for p in (split,locked,check,baseline)) and shutil.which(blender) and
            shutil.disk_usage(next(p for p in out.resolve().parents if p.exists())).free/2**30>51,
            'Check output, Blender and scratch space')
    lock=verify(split,locked)
    report=read(check/'audit.json')
    require(report['lock']==sha(locked/'lock.json') and report['holdout']==sha(split/'B/result.json')
            and all(sha(check/k)==h for k,h in report['outputs'].items()),'Changed validation evidence')
    spec=read(baseline/'surface.json')
    frame=spec.get('frame')
    if frame is None:
        merge=baseline.parent/'merged/merge.json'
        require(sha(merge)==spec['source'],'Wrong merge')
        frame=read(merge)['transform']
    model=baseline/'supported.ply'
    require(sha(model)==spec['outputs']['supported.ply'] and frame==lock['frame'],'Changed baseline or frame')
    with np.load(locked/'test.npz') as z,np.load(check/'results.npz') as b:
        out.mkdir(parents=True)
        labels=z['sections']
        status=b['status']
        x=z['xyz']
        np.savez(out/'pairs.npz',A=x.reshape(-1,3),B=b['observed'].reshape(-1,3),
                 labels=np.repeat(labels,x.shape[1]))
        distances=measure(out,model,{},blender)['_baseline'].reshape(2,*x.shape[:2])
        result={}
        for k in lock['sections']:
            mask=labels==k
            result[k]=novelty(b['distances'][0,mask],distances[:,mask],status[mask],z['area'][mask])
    require(sha(model)==spec['outputs']['supported.ply'],'Baseline changed')
    write(out/'gain.json',dict(baseline=sha(model),audit=sha(check/'audit.json'),code=sha(Path(__file__)),
          distances=sha(out/'distances.npz'),sections=result,applied=False))
    print(result)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('split','locked','check','baseline','out'):
        parser.add_argument(name,type=Path)
    parser.add_argument('--blender',default='blender')
    from .storage import parse_paths
    args=parse_paths(parser)
    run(args.split,args.locked,args.check,args.baseline,args.out,args.blender)

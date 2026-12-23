"""Test frozen A-only meshes using B stereo. No fitting and no mesh edits."""
import argparse
from pathlib import Path
import shutil
import numpy as np
from .blind_surface import verify, RULES
from .photo_audit import inputs, cloud
from .recovery_mesh import read, sha, write, get_mesh, votes
from .refine_evidence import require
from .model import glb
from .surface_guard import save_mesh


def classify(dist,hit,veto,support):
    """Distances arranged as [original, +normal, -normal] × patch × sample."""
    require(dist.shape==(3,)+hit.shape and hit.ndim==2 and hit.shape==veto.shape and
            support.shape==(len(hit),) and np.isfinite(dist).all() and (dist>=0).all()
            and hit.shape[1]==RULES['samples'],'Invalid held-out evidence')
    median,p90=np.quantile(dist,[.5,.9],axis=2)
    passed=(median<=RULES['median_m'])&(p90<=RULES['p90_m'])
    conflict=(veto>np.maximum(hit,1)).mean(1)
    result=np.full(len(hit),'confirmed',dtype='<U24')
    result[support<RULES['min_b_cells']]='few_independent_cells'
    result[conflict>RULES['max_conflict']]='depth_conflict'
    result[passed[1:].any(0)]='ambiguous'
    result[~passed[0]]='insufficient_support'
    return result,median,p90,passed,conflict


def check(trial,split,locked,out):
    from scipy.spatial import cKDTree
    require(not out.exists() and not any(out.resolve().is_relative_to(p.resolve()) for p in (trial,locked,split))
            and shutil.disk_usage(next(p for p in out.resolve().parents if p.exists())).free/2**30>51,
            'Choose fresh local output outside the inputs with 51 GiB free')
    r=verify(split,locked)
    digest=sha(locked/'lock.json')
    if r['prospective']:
        release=read(split/'release_B.json')
        require(release==dict(lock=digest,selection=r['selection']),'B not bound to this A lock')
    require(r['plan']==sha(trial/'plan/sections.json'),'Changed section boundaries')
    sel=inputs(trial,split)
    z=dict(np.load(locked/'test.npz',allow_pickle=False))
    b=cloud(split/'B/fused.ply',sel['frame'])
    tree=cKDTree(b['xyz'])
    x,n=z['xyz'],z['normals']
    d,nearest=tree.query(x,workers=4)
    shifted=[tree.query(x+sign*RULES['shift_m']*n,workers=4)[0] for sign in (1,-1)]
    distances=np.stack([d,*shifted])
    observed=b['xyz'][nearest]
    support=np.array([len(np.unique(np.floor(p[q<=RULES['median_m']]/RULES['cell_m']),axis=0))
                      for p,q in zip(observed,d)])
    depths=np.asarray(votes(x.reshape(-1,3),split/'B/high',sel['frame'],
                             tolerance=RULES['depth_tolerance_m'])).reshape(3,*d.shape)
    status,med,p90,passed,conflict=classify(distances,depths[0],depths[1],support)
    good=status=='confirmed'
    result={}
    for name in r['sections']:
        ids=z['sections']==name
        w=z['area'][ids]
        result[name]=dict(tested=int(ids.sum()),confirmed=int(good[ids].sum()),
            area_m2=float(w.sum()),confirmed_m2=float(w[good[ids]].sum()),
            passed_shape=passed[:,ids].sum(axis=1).tolist(),
            fraction_within_10cm=(np.average((distances[:,ids]<=.10).mean(2),axis=1,weights=w).tolist()
                                 if w.size else None),
            decisions={str(k):int((status[ids]==k).sum()) for k in np.unique(status[ids])})
    require(sha(locked/'lock.json')==digest and verify(split,locked)==r,'A changed during check')
    out.mkdir(parents=True)
    np.savez_compressed(out/'results.npz',status=status,distances=distances,support=support,
                        median=med,p90=p90,passed=passed,conflict=conflict,depths=depths,
                        observed=observed)
    if good.any():
        v,c,f=get_mesh(locked/'surface.ply')
        mask=good[z['group']]
        save_mesh(out/'confirmed.ply',v,c,f[mask])
        glb(out/'confirmed.glb',*get_mesh(out/'confirmed.ply'),4)
    write(out/'audit.json',dict(lock=digest,prospective=r['prospective'],holdout=sha(split/'B/result.json'),
          code=sha(Path(__file__)),rules=RULES,sections=result,applied=False,
          outputs={p.name:sha(p) for p in out.iterdir()}))
    print(result)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('trial','split','locked','out'):
        parser.add_argument(name,type=Path)
    from .storage import parse_paths
    args=parse_paths(parser)
    check(args.trial,args.split,args.locked,args.out)


if __name__=='__main__':
    main()

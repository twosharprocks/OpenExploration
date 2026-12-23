"""Secondary diagnostic for displaced rock matches, separate from the production gate."""
import argparse
from pathlib import Path
import numpy as np
from .blind_surface import verify
from .distortion import MODES, SIZES, deformation, material_points
from .photo_checks import tracks
from .photo_audit import inputs
from .recovery_mesh import read,sha,write,get_mesh
from .refine_evidence import require


def link(xyz,pairs):
    """Attach by A positions only. Retain the closest track per 5 cm cell."""
    from scipy.spatial import cKDTree
    a=pairs[:,6:9]
    d,nearest=cKDTree(xyz.reshape(-1,3)).query(a,workers=4)
    order=np.argsort(d,kind='stable')
    order=order[d[order]<=.04]
    select=np.unique(np.floor(a[order]/.05).astype(np.int64),axis=0,return_index=True)[1]
    ids=order[select]
    return ids,nearest[ids]


def errors(pairs,nearest,count,samples,shift=None):
    delta=pairs[:,6:9]-pairs[:,9:12]
    if shift is not None:
        delta+=shift.reshape(-1,3)[nearest]
    q=nearest//samples
    result=np.full(count,np.nan)
    for idx in np.flatnonzero(np.bincount(q,minlength=count)>=3):
        result[idx]=np.linalg.norm(np.median(delta[q==idx],axis=0))
    return result


def main():
    import pycolmap
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('trial','split','locked','benchmark','output'):
        p.add_argument(name,type=Path)
    from .storage import parse_paths
    args=parse_paths(p, writes="output")
    t,s,l,bench,out=args.trial,args.split,args.locked,args.benchmark,args.output
    require(not out.exists() and all(not out.resolve().is_relative_to(q.resolve()) for q in (t,s,l,bench)),
            'Use new output outside sources')
    verify(s,l)
    meta=read(bench/'receipt.json')
    require(all(sha(bench/k)==v for k,v in meta['files'].items()) and
            read(bench/'protocol.json')['lock']==sha(l/'lock.json'),'Invalid benchmark')
    sel=inputs(t,s)
    side={name:k for k,names in sel['names'].items() for name in names}
    data=tracks(pycolmap.Reconstruction(t/'bank/sparse'),side,sel['frame'],endpoints=True)
    z=dict(np.load(l/'test.npz'))
    xyz=z['xyz']
    v,_,f=get_mesh(l/'surface.ply')
    idx,w=material_points(v,f,z['group'],xyz)
    ids,nearest=link(xyz,data)
    args0=(data[ids],nearest,len(xyz),xyz.shape[1])
    base=errors(*args0)
    results={}
    for mode in MODES:
        offset=deformation(v,f,z,idx,w,mode)[0]
        results[mode]=np.stack([errors(*args0,offset*size*sign/100) for size in SIZES for sign in (-1,1)])
    out.mkdir(parents=True)
    np.savez_compressed(out/'tracks.npz',baseline=base,tracks=data[ids],nearest=nearest,**results)
    record=dict(reconstructed=len(data),anchors=len(ids),tested=int(np.isfinite(base).sum()),
                control_flagged=int((base>.04).sum()),threshold_m=.04,min_features=3,
                benchmark=sha(bench/'receipt.json'),arrays=sha(out/'tracks.npz'),code=sha(Path(__file__)))
    write(out/'summary.json',record)
    print(record)


if __name__=='__main__':
    main()

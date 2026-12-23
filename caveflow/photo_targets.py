"""Choose check locations from candidate rock patches and existing survey coverage."""
import argparse
import os
from pathlib import Path
import numpy as np
from .recovery_mesh import owner, read, sha, write, get_mesh
from .sections import load_plan
from .refine_evidence import require


def targets(trial,folders,out,seed=8026):
    trial,out=trial.resolve(),out.resolve()
    require(not out.exists() and not any(out.is_relative_to(p.resolve()) for p in [trial,*folders]),
            'Choose a new output directory outside the inputs')
    groups=[s['id'] for s in load_plan(trial/'plan',trial/'bank')]
    require(all(k.isalnum() for k in groups),'Invalid section identifiers')
    patches={}
    for folder in folders:
        require(folder.is_dir(),'Missing patch folder')
        for name in groups:
            for suffix in ('.ply','-rim.ply','-local.ply'):
                p=folder/(name+suffix)
                if p.is_file():
                    require(name not in patches,'Specify only one proposal for '+name)
                    patches[name]=p.resolve()
    require(patches,'No recognised patch names')
    base=trial/'model/supported.ply'
    require(sha(base)==read(trial/'model/surface.json')['outputs']['supported.ply'],'Changed trial mesh')
    v,_,f=get_mesh(base)
    centres=v[f].mean(1)
    labels=owner(trial)(centres)
    rng=np.random.default_rng(seed)
    data={}
    for k in groups:
        ids=np.flatnonzero(labels==k)
        require(len(ids)>0,'No existing surface for '+k)
        controls=centres[rng.choice(ids,160,replace=len(ids)<160)]
        if k in patches:
            x,_,faces=get_mesh(patches[k])
            candidate=x[faces].mean(1)
            data[k]=np.vstack([candidate[rng.choice(len(candidate),480,replace=True)],controls])
        else:
            data[k]=controls
    out.mkdir(parents=True)
    with (out/'targets.npz').open('xb') as fd:
        np.savez(fd,**data)
    files={}
    for k,p in patches.items():
        try:
            path=os.path.relpath(p,out)
        except ValueError:
            path=str(p)
        files[k]=dict(file=path,sha=sha(p))
    write(out/'patches.json',files)
    write(out/'targets.json',dict(seed=seed,base=sha(base),targets=sha(out/'targets.npz'),
                                 manifest=sha(out/'patches.json'),code=sha(Path(__file__))))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('trial',type=Path)
    p.add_argument('out',type=Path)
    p.add_argument('folders',type=Path,nargs='+')
    from .storage import parse_paths
    args=parse_paths(p)
    targets(args.trial,args.folders,args.out)


if __name__=='__main__':
    main()

"""Freeze spatial controls from split A before measuring split B."""
from pathlib import Path
import numpy as np
from .whole import voxel
from .recovery_mesh import owner, read, sha, write
from .photo_audit import cloud
from .refine_evidence import require


def freeze(trial,split,out):
    result=read(split/'A/result.json')
    require(result['selection']==sha(split/'selection.json') and
            result['fused']==sha(split/'A/fused.ply'),'A changed')
    frame=read(split/'selection.json')['frame']
    a=voxel(cloud(split/'A/fused.ply',frame),.10)
    labels=owner(trial)(a['xyz'])
    select=labels!=''
    out.mkdir(parents=True)
    with (out/'samples.npz').open('xb') as fd:
        np.savez(fd,x=a['xyz'][select],n=a['normal'][select],labels=labels[select])
    write(out/'frozen.json',dict(count=int(select.sum()),selection=result['selection'],
          samples=sha(out/'samples.npz'),first=result['fused'],code=sha(Path(__file__))))
    print('Fixed',int(select.sum()),'controls from A only',flush=True)


if __name__=='__main__':
    import sys
    freeze(*map(Path,sys.argv[1:]))

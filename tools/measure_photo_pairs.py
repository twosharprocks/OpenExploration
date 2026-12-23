"""Measure paired points in Blender. Read no comparison model."""
import json
import sys
from pathlib import Path
import numpy as np
import bpy
sys.path.insert(0,str(Path(__file__).resolve().parent))
import compare_surfaces as cf


def main(directory):
    spec=json.loads((directory/'measure.json').read_bytes())
    samples=np.load(directory/'pairs.npz',allow_pickle=False)
    data={}
    for name,record in spec.items():
        p=Path(record['path'])
        if p.suffix.lower()!='.ply' or cf.sha(p)!=record['sha']:
            raise ValueError('Unexpected surface '+name)
        obj=cf.load_mesh(p)
        if not np.allclose(obj.matrix_world,np.eye(4)):
            raise ValueError('Expected local metric coordinates')
        mask=np.ones(len(samples['labels']),bool) if name=='_baseline' else samples['labels']==name
        data[name]=np.array([cf.distances(samples[k][mask],obj) for k in 'AB'])
        print(name,int(mask.sum()),flush=True)
    with (directory/'distances.npz').open('xb') as fd:
        np.savez(fd,**data)


if __name__=='__main__':
    main(Path(sys.argv[sys.argv.index('--')+1]))

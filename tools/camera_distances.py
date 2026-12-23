"""Compute paired point-to-triangle distances only on immutable local meshes."""
import sys
import json
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
import compare_surfaces as cf


def main(root):
    plan=json.loads((root/'measure.json').read_bytes())
    if cf.sha(root/'samples.npz')!=plan['samples']:
        raise ValueError('Changed samples')
    data=dict(np.load(root/'samples.npz',allow_pickle=False))
    output={}
    for key,model in plan['mesh'].items():
        path=Path(model['path'])
        if path.suffix.lower()!='.ply' or cf.sha(path)!=model['sha']:
            raise ValueError('Changed model')
        obj=cf.load_mesh(path)
        if not np.allclose(obj.matrix_world,np.eye(4)):
            raise ValueError('Expected local coordinates')
        if key in ('base','fine'):
            output[key]=cf.distances(data['xyz'],obj)
        else:
            points=data['local']
            dist=np.zeros(len(points))
            faces=np.zeros(len(points),dtype=np.int64)
            for i,p in enumerate(points):
                hit,y,_,face=obj.closest_point_on_mesh(p,distance=1e4)
                if not hit:
                    raise ValueError('No closest point')
                dist[i]=np.linalg.norm(np.asarray(y)-p)
                faces[i]=face
            output[key]=dist
            output[key+'_face']=faces
    with (root/'distances.npz').open('xb') as stream:
        np.savez_compressed(stream,**output)


if __name__=='__main__':
    main(Path(sys.argv[sys.argv.index('--')+1]))

"""Blender worker for fixed-frame measurements. Never optimise against the reference."""
import sys
from pathlib import Path
import json
import bpy
import numpy as np
from mathutils.bvhtree import BVHTree
sys.path.insert(0,str(Path(__file__).resolve().parent))
import compare_surfaces as cf


def crossings(base, patches):
    # Vertex ids used here are those of the combined mesh, even at the old rim.
    v,f=cf.arrays(base)
    ids=patches['tri']
    x=np.vstack((v,patches['new']))
    if len(v)!=int(patches['original']):
        raise ValueError('Vertex count changed')
    tree=BVHTree.FromObject(base,bpy.context.evaluated_depsgraph_get())
    used,inv=np.unique(ids,return_inverse=True)
    add=BVHTree.FromPolygons(x[used].tolist(),inv.reshape(-1,3).tolist(),all_triangles=True)
    bad=np.zeros(len(ids),bool)
    for a,b in add.overlap(tree):
        if not np.isin(ids[a],f[b]).any():
            bad[a]=True
    for a,b in add.overlap(add):
        if a<b and not np.isin(ids[a],ids[b]).any():
            bad[a]=bad[b]=True
    return bad


def main(root):
    spec=json.loads((root/'request.json').read_bytes())
    points=np.load(root/'samples.npy',allow_pickle=False)
    ref=Path(spec['reference'])
    if cf.sha(ref)!=spec['reference_sha256']:
        raise ValueError('Reference changed')
    if ref.suffix.lower()=='.blend':
        bpy.ops.wm.open_mainfile(filepath=str(ref),load_ui=False,use_scripts=False)
        obj=(bpy.data.objects[spec['object']] if spec.get('object') else
             max((o for o in bpy.context.scene.objects if o.type=='MESH'),key=lambda o:len(o.data.polygons)))
    else:
        obj=cf.load_mesh(ref)
    if not np.allclose(obj.matrix_world,np.eye(4)) or obj.modifiers:
        raise ValueError('Apply reference transform and modifiers first')
    source=Path(spec['model'])
    if cf.sha(source)!=spec['model_sha256']:
        raise ValueError('Surface changed')
    base=cf.load_mesh(source)
    print('Measuring',len(points),'fixed positions against',source.name,flush=True)
    before=cf.distances(points,base)
    report=dict(reference_object=obj.name,reference_faces=len(obj.data.polygons),
                model_faces=len(base.data.polygons),version=bpy.app.version_string)
    if 'glb' in spec:
        fwd=cf.distances(cf.sample(cf.arrays(base),np.zeros(3),1e5,100000,20261222),obj)
        bpy.ops.import_scene.gltf(filepath=spec['glb'])
        count=sum(len(o.data.polygons) for o in bpy.context.selected_objects if o.type=='MESH')
        if count!=report['model_faces']:
            raise ValueError('GLB face count mismatch')
        report.update(glb_faces=count,forward=cf.summary(fwd))
        np.savez(root/'check.npz',reverse=before,forward=fwd)
    else:
        topology=np.load(root/'proposals.npz',allow_pickle=False)
        bad=crossings(base,topology)
        np.savez(root/'check.npz',reverse=before,bad=bad)
        for k,n in spec['patches'].items():
            patch=cf.load_mesh(root/(k+'.ply'))
            data=cf.arrays(patch)
            if len(data[1])!=n:
                raise ValueError('Changed patch size')
            forward=cf.distances(cf.sample(data,np.zeros(3),1e5,20000,20261222),obj)
            reverse=cf.distances(points,patch)
            np.savez(root/(k+'.npz'),forward=forward,reverse=reverse)
            print(k,n,'faces, median and P90',np.quantile(forward,[.5,.9]),flush=True)
    with (root/'measured.json').open('x') as fd:
        json.dump(report,fd,indent=2)


if __name__=='__main__':
    main(Path(sys.argv[sys.argv.index('--')+1]))

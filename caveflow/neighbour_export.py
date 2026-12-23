"""Export one screened local adjustment as a separate, reversible working model."""
import argparse
from pathlib import Path
import shutil
import numpy as np

from .model import glb
from .neighbour_fit import quality
from .neighbour_search import verify_results
from .recovery_mesh import get_mesh, read, sha, write
from .refine_evidence import require
from .surface_guard import save_mesh


def run(working, fit, key, out):
    require(not out.exists() and all(not out.resolve().is_relative_to(p.resolve()) for p in (working,fit))
            and shutil.disk_usage(next(p for p in out.resolve().parents if p.exists())).free/2**30>52,
            'Choose new local output with sufficient free space')
    proof = verify_results(fit)
    parent = read(working/'surface.json')
    require(sha(working/'surface.json') == proof['working'] and all(
        sha(working/k)==h for k,h in parent['outputs'].items()),'Changed baseline')
    candidates = [r for r in read(fit/'assessment.json') if r['decision']=='candidate' and r['key']==key]
    require(len(candidates)==1,'Choose one screened candidate')
    v, rgb, f = get_mesh(working/'supported.ply')
    with np.load(fit/'experiments.npz') as z:
        idx, xyz = z[key+'_ids'], z[key+'_xyz']
    require(idx.ndim==1 and len(idx)>0 and np.all(np.diff(idx)>0) and idx.min()>=0 and idx.max()<len(v)
            and xyz.shape==(len(idx),3) and np.isfinite(xyz).all(), 'Invalid sparse update')
    revised = v.copy()
    revised[idx] = xyz
    changed = np.flatnonzero(np.any(v!=revised,axis=1))
    shift = np.linalg.norm(revised[changed]-v[changed],axis=1)
    check = quality(v,revised,f)
    require(check['passes'] and len(changed)==candidates[0]['geometry']['vertices']
            and shift.max()<=candidates[0]['length_mm']/1000+5e-6, 'Failed geometry check')
    out.mkdir(parents=True)
    save_mesh(out/'supported.ply',revised,rgb,f)
    glb(out/'surface.glb',revised,rgb,f,4)
    new, colours, faces = get_mesh(out/'supported.ply')
    require(np.array_equal(new,revised) and np.array_equal(colours,rgb)
            and np.array_equal(faces,f), 'Export altered geometry or colour')
    np.savez_compressed(out/'undo.npz',indices=changed,xyz=v[changed])
    tri = new[f]
    area = np.linalg.norm(np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]),axis=1).sum()*.5
    write(out/'surface.json',dict(frame=parent['frame'],baseline=proof['working'],key=key,
          assessment=sha(fit/'receipt.json'),vertices=len(v),faces=len(f),area_m2=float(area),
          geometry=check,max_move_mm=float(shift.max()*1000),code=sha(Path(__file__)),
          outputs={n:sha(out/n) for n in ('supported.ply','surface.glb','undo.npz')}))
    print(check)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('working','fit'):
        parser.add_argument(name,type=Path)
    parser.add_argument('key')
    parser.add_argument('out',type=Path)
    from .storage import parse_paths
    run(**vars(parse_paths(parser)))

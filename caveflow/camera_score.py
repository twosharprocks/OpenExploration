"""Evaluate paired, locked surfaces with a disjoint photographic stream."""
import argparse
from pathlib import Path
import shutil
import subprocess
import numpy as np

from .blind_surface import RULES
from .camera_freeze import verify, signature
from .coverage_stop import decision
from .distortion import score
from .photo_audit import inputs, cloud, WORKER
from .recovery_mesh import read, write, sha, get_mesh, owner
from .refine_evidence import require

WORKER = WORKER.with_name('camera_distances.py')


def quantiles(x):
    return np.quantile(x, [.5,.9]).tolist() if len(x) else None


def compare(before, after, area, threshold=5., tolerance=.10):
    """Count raw net coverage even when the candidate fails its fit test."""
    if not len(before) and not len(after):
        return dict(reason='no_samples', continue_refinement=False)
    raw = decision(before, after, True, threshold, tolerance)
    shared = (before<=tolerance)&(after<=tolerance)
    old, new = quantiles(before[shared]), quantiles(after[shared])
    sufficient = (shared.sum()>=30 and min(area)>0)
    fit = bool(sufficient and area[1]>=area[0] and new[0]<=RULES['median_m']
               and new[1]<=RULES['p90_m'])
    result = decision(before, after, fit, threshold, tolerance)
    if not sufficient:
        result['reason']='insufficient_overlap'
    return dict(result, raw=raw, common=int(shared.sum()), paired_before_m=old,
                paired_after_m=new, confirmed_m2=area, fit=fit)


def local_test(local, changed, values):
    old, new = values['prior'], values['experimental']
    use = changed[values['prior_face']] & (old<=.1)
    cells = np.floor(local[use]/.10)
    delta = new[use]-old[use]
    return dict(nearby=len(local), samples=int(use.sum()),
                cells_10cm=len(np.unique(cells,axis=0)),
                prior_m=quantiles(old[use]), experimental_m=quantiles(new[use]),
                delta_m=quantiles(delta), improved=int((delta<0).sum()),
                worsened=int((delta>0).sum()), retrospective_only=True)


def patches(folder, root, points, tree, sel, out, key):
    z = dict(np.load(folder/'test.npz', allow_pickle=False))
    metrics = score(z['xyz'], z['normals'], tree, points, root/'B/high', sel['frame'])
    np.savez_compressed(out/(key+'.npz'), **metrics)
    result = {}
    for name in [*sel['groups'], 'total']:
        mask = z['sections']==name if name!='total' else np.ones(len(z['area']),bool)
        good = (metrics['status']=='confirmed') & mask
        result[name] = dict(tested=int(mask.sum()), confirmed=int(good.sum()),
                            tested_m2=float(z['area'][mask].sum()),
                            confirmed_m2=float(z['area'][good].sum()),
                            statuses={k:int(sum(metrics['status'][mask]==k))
                                      for k in np.unique(metrics['status'][mask]).tolist()})
    return result


def run(trial, root, out, blender, baseline=None, candidate=None):
    from scipy.spatial import cKDTree
    frozen = verify(root)
    require(read(root/'release.json')==dict(lock=sha(root/'frozen.json'),
            selection=sha(root/'selection.json')) and frozen['voxel_m']==.02,
            'Validation release mismatch')
    sel = inputs(trial,root)
    require(sel['plan']==sha(trial/'plan/sections.json') and
            read(root/'B/fresh.json')['selection']==frozen['selection'] and
            'total' not in sel['groups'], 'Check section ownership or validation selection')
    prior = [p for p in (baseline,candidate) if p is not None]
    require(blender and not out.exists() and len(prior) in (0,2)
            and all(not out.resolve().is_relative_to(d.resolve()) for d in [trial,*prior])
            and [signature(d) for d in prior]==frozen['prior']
            and shutil.disk_usage(next(d for d in out.resolve().parents if d.exists())).free/2**30>52,
            'Check Blender, comparisons, fresh output and disk reserve')
    meshes = {'base':root/'locked/surface.ply','fine':root/'fine/locked/surface.ply'}
    points = cloud(root/'B/fused.ply',sel['frame'])['xyz']
    labels = owner(trial)(points)
    keep = np.isin(labels,list(sel['groups']))
    require(keep.any(),'No validation samples within target regions')
    local = points[:0]
    if prior:
        meshes.update(prior=baseline/'supported.ply',experimental=candidate/'supported.ply')
        v,_,f = get_mesh(meshes['prior'])
        w,_,g = get_mesh(meshes['experimental'])
        require(v.shape==w.shape and np.array_equal(f,g), 'Topology changed')
        moved = (v!=w).any(1)
        changed = moved[f].any(1)
        require(changed.any(),'No changed triangles')
        local = points[cKDTree(v[moved]).query(points, distance_upper_bound=.20, workers=4)[0]<.20]
    out.mkdir(parents=True)
    np.savez_compressed(out/'samples.npz', xyz=points[keep], labels=labels[keep], local=local)
    write(out/'measure.json',dict(samples=sha(out/'samples.npz'),
          mesh={k:dict(path=str(p.resolve()),sha=sha(p)) for k,p in meshes.items()}))
    with (out/'blender.log').open('xb') as log:
        subprocess.run([blender,'--background','--factory-startup','--disable-autoexec',
                        '--python-exit-code','1','--python',str(WORKER),'--',str(out.resolve())],
                        stdout=log,stderr=subprocess.STDOUT,check=True)
    values = dict(np.load(out/'distances.npz',allow_pickle=False))
    tree = cKDTree(points)
    checks = {k:patches(meshes[k].parent,root,points,tree,sel,out,k) for k in ('base','fine')}
    result = {}
    for name in [*sel['groups'],'total']:
        use = labels[keep]==name if name!='total' else np.ones(int(keep.sum()),bool)
        area = [checks[k][name]['confirmed_m2'] for k in ('base','fine')]
        result[name] = compare(values['base'][use],values['fine'][use],area,
                               frozen['threshold_pct'],frozen['tolerance_m'])
    write(out/'score.json',dict(sections=result,patches=checks,rules=RULES,
          retrospective=local_test(local,changed,values) if prior else None,
          validation_samples=len(points),frozen=sha(root/'frozen.json'),release=sha(root/'release.json'),
          validation=sha(root/'B/result.json'),code=sha(Path(__file__)),worker=sha(WORKER),
          files={p.name:sha(p) for p in out.iterdir()}))
    print(result)


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('trial','root','out'):
        p.add_argument(name,type=Path)
    p.add_argument('--blender',default='blender')
    p.add_argument('--baseline',type=Path)
    p.add_argument('--candidate',type=Path)
    from .storage import parse_paths
    a = parse_paths(p)
    run(a.trial,a.root,a.out,shutil.which(a.blender),a.baseline,a.candidate)

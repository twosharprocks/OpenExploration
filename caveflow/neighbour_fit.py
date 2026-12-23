"""Test a local surface displacement using reserved rays and existing mesh connectivity."""
import argparse
from pathlib import Path
import shutil

import numpy as np

from .neighbour_search import Neighbourhood, verify_results, face_graph
from .wide_search import unit
from .wide_verify import fit, errors
from .refine_evidence import require
from .recovery_mesh import get_mesh, read, sha, write


def assess(before, after):
    if not len(before):
        return dict(count=0, passes=False)
    a, b = np.asarray(before), np.asarray(after)
    lo, hi = np.quantile(a,[.5,.9])
    new, tail = np.quantile(b,[.5,.9])
    return dict(count=len(a), improved=int((b<a).sum()), median_mm=[float(lo*1000),float(new*1000)],
                p90_mm=[float(hi*1000),float(tail*1000)],
                passes=bool(len(a)>=3 and new < .95*lo and tail <= hi and (b<a).mean()>.5))


def ray_control(point, views):
    if len(views)<2:
        return None
    xyz = fit(point, views)
    rays = unit(xyz-np.array([v[0] for v in views]))
    angle = float(np.degrees(np.arccos(np.clip((rays@rays.T).min(),-1,1))))
    if angle<3 or max(errors(xyz,views))>2:
        return None
    return xyz


def taper(v, f, patch, points):
    """Smoothly attenuate from supported faces. Pin open and non-manifold boundaries."""
    from scipy.sparse.csgraph import dijkstra
    faces = f[patch.ids]
    graph = face_graph(faces,patch.tri)
    nodes = np.array([patch.snap(x)[0] for x in points])
    reach = dijkstra(graph,directed=False,indices=nodes,min_only=True)
    edge = np.sort(faces[:,[[0,1],[1,2],[2,0]]].reshape(-1,2),axis=1)
    edges, counts = np.unique(edge,axis=0,return_counts=True)
    border = np.isin(faces,edges[counts!=2]).any(1)
    limits = np.flatnonzero(border)
    far = (dijkstra(graph,directed=False,indices=limits,min_only=True)
           if len(limits) else np.full(len(faces),np.inf))
    def ramp(x):
        return .5-.5*np.cos(np.pi*np.clip(x,0,1))
    amplitude = ramp((.40-reach)/.30)*ramp(far/.15)
    weights = np.ones(len(v))
    np.minimum.at(weights, faces.ravel(), np.repeat(amplitude,3))
    fixed = np.ones(len(f),bool)
    fixed[patch.ids] = False
    weights[f[fixed].ravel()] = 0
    weights[np.setdiff1d(np.arange(len(v)), faces)] = 0
    return weights


def pinned_taper(v, f, patch, points, distance):
    """Use a connected support mask and limit the field by distance to fixed vertices."""
    from scipy.spatial import cKDTree
    from scipy.sparse.csgraph import dijkstra
    local = f[patch.ids]
    nodes = np.array([patch.snap(x)[0] for x in points])
    reach = dijkstra(face_graph(local,patch.tri),directed=False,indices=nodes[2:],min_only=True)
    allowed = np.zeros(len(f),bool)
    allowed[patch.ids] = reach < .50
    fixed = np.zeros(len(v),bool)
    fixed[f[~allowed].ravel()] = True
    fixed[local[nodes[:2]].ravel()] = True
    edges = np.sort(local[:,[[0,1],[1,2],[2,0]]].reshape(-1,2),axis=1)
    unique, count = np.unique(edges,axis=0,return_counts=True)
    fixed[unique[count != 2].ravel()] = True
    # Freeze slivers where float32 storage alone could overwhelm the strain budget.
    tri = patch.tri
    span = np.linalg.norm(np.roll(tri,1,axis=1)-tri,axis=2).max(1)
    area = np.linalg.norm(np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]),axis=1)
    fixed[local[area < span*.00025].ravel()] = True
    ids = np.unique(local)
    free = ids[~fixed[ids]]
    weights = np.zeros(len(v))
    if not len(free):
        return weights
    near = cKDTree(points[2:]).query(v[free])[0]
    locked = ids[fixed[ids]]
    spacing = cKDTree(v[locked]).query(v[free])[0] if len(locked) else np.full(len(free),np.inf)
    width = max(.16, distance*22)
    ramp = np.clip(np.minimum(spacing,.36-near)/width,0,1)
    weights[free] = ramp*ramp*(3-2*ramp)
    return weights


def quality(original, trial, faces):
    changed = np.any(original != trial,axis=1)
    ids = np.flatnonzero(changed[faces].any(axis=1))
    if not len(ids):
        return dict(faces=0,passes=False)
    a,b = [v[faces[ids]] for v in (original,trial)]
    def normal(t):
        return np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0])
    def lengths(t):
        return np.linalg.norm(t-np.roll(t,1,axis=1),axis=2)
    angle = float(np.degrees(np.arccos(np.clip(np.sum(unit(normal(a))*unit(normal(b)),axis=1).min(),-1,1))))
    strain = float(np.max(abs(lengths(b)/np.maximum(lengths(a),1e-12)-1)))
    return dict(faces=len(ids),vertices=int(changed.sum()),max_angle_deg=angle,
                max_length_change=strain, passes=bool(angle < 10 and strain < .1))


def compare(mesh, candidate, points):
    return assess([mesh.snap(x)[2] for x in points],[candidate.snap(x)[2] for x in points])


def evaluate(v, f, group, rows, radius, reserved):
    ids = group['anchors']+group['selected']
    anchors = np.array([rows[k]['proposal'] for k in group['anchors']])
    patch = Neighbourhood(v,f,anchors,radius)
    keep = list(group['anchors'])
    points = list(anchors)
    for k in group['selected']:
        if rows[k]['status'] != 'supported':
            continue
        x = np.asarray(rows[k]['proposal'])
        if patch.inspect(x)['eligible'] and min(np.linalg.norm(x-p) for p in points)>=.05:
            keep.append(k)
            points.append(x)
    record = dict(section=group['section'],group=group['group'],tracks=keep,decision='hold')
    if len(keep)<3 or not patch.connected:
        return record, None
    points = np.asarray(points)
    offsets = np.array([x-patch.snap(x)[1] for x in points])
    shift = np.median(offsets,axis=0)
    aligned = unit(offsets) @ unit(shift) >= .5
    leave = [patch.snap(x-np.median(np.delete(offsets,i,axis=0),axis=0))[2] for i,x in enumerate(points)]
    general = assess(np.linalg.norm(offsets,axis=1),leave)
    record.update(offset_m=shift.tolist(), length_mm=float(np.linalg.norm(shift)*1000),
                  aligned=int(aligned.sum()), leave_one_out=general)
    if not (aligned.mean()>=.75 and general['passes'] and np.linalg.norm(shift)<=.04):
        record['reason'] = 'inconsistent mesh offsets'
        return record, None
    wt = pinned_taper(v,f,patch,points,np.linalg.norm(shift))
    new = v.copy()
    moved = np.flatnonzero(wt>0)
    new[moved] = (v[moved]+wt[moved,None]*shift).astype(np.float32)
    for node,_,_ in patch.snaps:
        face = f[patch.ids[node]]
        require(np.array_equal(new[face],v[face]), 'Anchor face moved')
    revised = Neighbourhood(new,f,anchors,radius)
    checks = {}
    for k in ids:
        views = reserved(k,ids)
        estimate = ray_control(np.array(rows[k]['original']),views)
        if estimate is not None and np.linalg.norm(estimate-patch.centre) <= radius+.10:
            checks[k] = estimate
    fit_check = compare(patch,revised,points)
    all_check = compare(patch,revised,list(checks.values()))
    subset = compare(patch,revised,[x for k,x in checks.items() if k in keep])
    geometry = quality(v,new,f)
    record.update(surface=fit_check, reserve_all=all_check, reserve_support=subset,
                  controls=[dict(track=k,xyz=x.tolist(),before_mm=1000*patch.snap(x)[2],
                                 after_mm=1000*revised.snap(x)[2]) for k,x in checks.items()],
                  geometry=geometry)
    if all(t['passes'] for t in (fit_check,all_check,subset,geometry)):
        record['decision'] = 'candidate'
    else:
        record['reason'] = 'failed '+', '.join(name for name,t in zip(
            ('surface','all controls','supported controls','geometry'),(fit_check,all_check,subset,geometry))
            if not t['passes'])
    return record, (moved,new[moved])


def run(working, matches, parent, old_reserve, plan, verified, reserve, out):
    require(not out.exists() and all(not out.resolve().is_relative_to(p.resolve()) for p in
            (working,matches,parent,old_reserve,plan,verified,reserve))
            and shutil.disk_usage(next(p for p in out.resolve().parents if p.exists())).free/2**30 > 52,
            'Choose a fresh local destination')
    p = verify_results(plan)
    old, current = verify_results(parent), verify_results(verified)
    m = read(matches/'match.json')
    model = read(working/'surface.json')
    require(p['verified']==sha(parent/'receipt.json') and p['working']==sha(working/'surface.json')
            and current['search']==sha(plan/'receipt.json') and p['matches']==sha(matches/'match.json')
            and m['rays']==sha(matches/'rays.npz')
            and all(sha(working/k)==h for k,h in model['outputs'].items()),'Changed inputs')
    v,_,f = get_mesh(working/'supported.ply')
    data = dict(np.load(matches/'rays.npz'))
    cam = dict(np.load(plan/'cameras.npz'))
    names = read(plan/'search.json')['names']
    rows, observations = {}, {}
    for root,r,test in [(parent,old,old_reserve),(verified,current,reserve)]:
        require(sha(test/'receipt.json')==r['reserve']
                and read(test/'receipt.json')['views']==sha(test/'views.json'),'Changed reserve')
        batch = {t['track']:t for t in read(root/'predictions.json')}
        require(not set(batch).intersection(rows),'Previously tested track')
        rows.update(batch)
        for view in read(test/'views.json')['results']:
            if view['match']:
                observations.setdefault(view['track'],[]).append((view['image'],view['match']['uv']))
    def reserved(k,ids):
        exclude = {m['names'][i] for i in data['image'][np.isin(data['track'],ids)]}
        exclude.update(n for key in ids for n in rows[key]['fit_names'])
        return [(cam['centre'][j],cam['projection'][j],np.asarray(uv)) for j,uv in observations.get(k,[])
                if names[j] not in exclude]
    settings = read(plan/'plan.json')
    reports, changes = [], {}
    for g in settings['groups']:
        report,change = evaluate(v,f,g,rows,settings['radius'],reserved)
        if change is not None:
            key = g['section']+'_'+g['group']
            changes[key+'_ids'], changes[key+'_xyz'] = change
            report['key'] = key
        reports.append(report)
        print(report['section'],len(report['tracks']),report['decision'],report.get('reason',''))
    out.mkdir(parents=True)
    np.savez_compressed(out/'experiments.npz',**changes)
    write(out/'assessment.json',reports)
    write(out/'receipt.json',dict(code=sha(Path(__file__)), working=p['working'],
          plan=sha(plan/'receipt.json'),verified=sha(verified/'receipt.json'),
          outputs={n:sha(out/n) for n in ('assessment.json','experiments.npz')}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('working','matches','parent','old_reserve','plan','verified','reserve','out'):
        parser.add_argument(name,type=Path)
    from .storage import parse_paths
    run(**vars(parse_paths(parser)))

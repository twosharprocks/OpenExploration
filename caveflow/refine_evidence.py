"""Recover candidate faces from original fused measurements in a frozen metric frame."""
from pathlib import Path
import numpy as np
from .__main__ import sha, write
from .recovery_mesh import read, get_mesh, owner, votes, verify_poses
from .recovery_pool import support, select
from .recovery_rim import probes
from .coverage_stop import remaining
from .sections import load_plan


def require(ok, message):
    if not ok:
        raise ValueError(message)


def topology(source, current, kept):
    """Resolve indices through compaction. Freeze any previously deformed edges."""
    from scipy.spatial import cKDTree
    x, rgb, triangles = source
    v, c, f = current
    used = np.unique(triangles[kept])
    extra = len(v) - len(used)
    require(extra >= 0, "Working model loses original vertices")
    if extra:
        d, ids = cKDTree(x).query(v[len(used):], k=2)
        require(np.all(d[:, 0] == 0) and np.all(d[:, 1] > 0), "Ambiguous extra vertex")
        used = np.r_[used, ids[:, 0]]
    mapping = np.full(len(x), -1, dtype=np.int64)
    mapping[used] = np.arange(len(v))
    require(np.array_equal(mapping[used], np.arange(len(v))) and
            np.array_equal(rgb[used], c), "Changed colour or index")
    n = int(kept.sum())
    require(np.array_equal(mapping[triangles[kept]], f[:n]), "Changed baseline topology")
    taken = kept.copy()
    if len(f) > n:
        lookup = {tuple(t): i for i,t in zip(np.flatnonzero(~kept),triangles[~kept])}
        for t in used[f[n:]]:
            i = lookup.get(tuple(t))
            require(i is not None and not taken[i], "Unrecognised or repeated triangle")
            taken[i] = True
    moved = np.zeros(len(x),bool)
    moved[used] = (x[used] != v).any(1)
    return mapping, taken, moved


def load_inputs(trial, base):
    meta = read(trial/'model/surface.json')
    current = read(base/'surface.json')
    merge = read(trial/'merged/merge.json')
    frame = (merge['transform'] if base.resolve()==(trial/'model').resolve()
             else current['frame'])
    require(meta['source']==sha(trial/'merged/merge.json') and
            merge['overlap']==sha(trial/'merged/overlap.json') and
            frame==merge['transform'] and
            current['outputs']['supported.ply']==sha(base/'supported.ply'), 'Changed metric inputs')
    for name in ('candidate.ply','keep.npy','supported.ply'):
        require(meta['outputs'][name]==sha(trial/'model'/name), 'Changed original surface')
    source=get_mesh(trial/'model/candidate.ply')
    current_mesh=get_mesh(base/'supported.ply')
    kept=np.load(trial/'model/keep.npy', allow_pickle=False)
    return source,current_mesh,topology(source,current_mesh,kept)


def prepare(trial,base,out,additional=None):
    bank=trial/'bank'
    frame=read(trial/'merged/merge.json')['transform']
    depth=read(bank/'bank.json')
    require(not depth['missing'] and all(sha(bank/'sparse'/k)==h for k,h in depth['sparse'].items()),
            'Incomplete bank or changed poses')
    old=read(base/'decision.json') if (base/'decision.json').exists() else dict(sections={})
    if old['sections']:
        require(old['bank']==sha(bank/'bank.json'), 'Previous decisions use another bank')
        require(sha(base/'supported.ply')==read(base/'surface.json')['outputs']['supported.ply'],
                'Changed working model')
    plan=load_plan(trial/'plan',bank)
    groups=[s['id'] for s in plan]
    require(len(set(groups))==len(groups) and all(k.isalnum() for k in groups),'Invalid section identifiers')
    active=[k for k in groups if k not in old['sections'] or remaining([k],old)]
    if not active:
        return dict(active=[],groups=groups,previous=old['sections'])
    source,_,(mapping,taken,moved)=load_inputs(trial,base)
    x,_,tri=source
    meta=read(trial/'model/surface.json')
    net=read(trial/'merged/overlap.json')
    require(net['connected'] and set(net['tiles'])==set(groups),'Missing or disconnected tiles')
    paths=[]
    bank_sha=sha(bank/'bank.json')
    plan_sha=sha(trial/'plan/sections.json')
    for name,record in net['tiles'].items():
        tile=trial/'tiles'/name
        run=read(tile/'run.json')
        require(sha(tile/'run.json')==record['run'] and run['plan']==plan_sha and
                run['bank']==bank_sha and run['cloud']==sha(tile/'fused.ply'),'Changed tile '+name)
        paths.append(tile/'fused.ply')
    excluded=set()
    if additional:
        views=read(additional/'views.json')
        evidence=read(additional/'pooled/evidence.json')
        require(views['bank']==sha(bank/'bank.json') and views['transform']==frame and
                evidence['selection']==sha(additional/'views.json') and
                evidence['depth']==sha(additional/'high/bank.json') and
                evidence['fused']==sha(additional/'fused.ply'),'Wrong additional stereo')
        excluded=verify_poses(trial,additional,views)
        paths.append(additional/'fused.ply')
    idx=np.flatnonzero(~taken & ~moved[tri].any(axis=1))
    labels=owner(trial)(x[tri[idx]].mean(1))
    points,edge,area=probes(x,tri[idx])
    use=np.isin(labels,active)&(edge<=meta['max_edge'])&(area>0)
    ids,labels,pts,area=(a[use] for a in (idx,labels,points,area))
    print(len(active),'active sections,',len(ids),'candidate triangles',flush=True)
    distance=np.empty((0,7))
    high=low=np.zeros((3,0))
    ok=np.zeros(len(ids),bool)
    if len(ids):
        _,distance=support(pts,frame,paths,meta['tolerance'])
        valid=(distance<=meta['tolerance']).all(1)
        print(int(valid.sum()),'pass all seven probes',flush=True)
        centres=pts[valid,-1]
        if len(centres):
            low=np.stack(votes(centres,bank,frame,skip=excluded,tolerance=.035))
            high=(np.stack(votes(centres,additional/'high',frame,tolerance=.035))
                  if additional else np.zeros_like(low))
            ok[valid]=select(distance[valid],high,low,np.arange(len(centres)),meta['tolerance'])
    out.mkdir(parents=True,exist_ok=True)
    with (out/'evidence.npz').open('xb') as fd:
        np.savez_compressed(fd,ids=ids,labels=labels,area=area,dist=distance,high=high,low=low,ok=ok)
    result=dict(groups=groups,active=active,previous=old['sections'],bank=sha(bank/'bank.json'),
                parent=sha(base/'supported.ply'),frame=frame,source=sha(trial/'model/candidate.ply'),
                plan=sha(trial/'plan/sections.json'),depth_cameras=len(depth['maps']),
                overlap=sha(trial/'merged/overlap.json'),additional_cameras=len(excluded),
                extra_fusion=sha(paths[-1]) if additional else None,
                evidence=sha(out/'evidence.npz'),code=sha(Path(__file__)),
                eligible={k:int((ok&(labels==k)).sum()) for k in groups})
    write(out/'evidence.json',result)
    print(result['eligible'],flush=True)
    return result

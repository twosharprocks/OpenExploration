"""Lock local A-only rock meshes and tests before generating B stereo."""
import argparse
from pathlib import Path
import shutil
import numpy as np
from .recovery_mesh import read,write,sha,get_mesh,owner,verify_poses
from .depth_bank import command
from .photo_checks import sample
from .refine_evidence import require
from .model import glb
from .whole import HEADER,voxel,oriented
from .surface_guard import measure,screen,save_mesh
from .sections import load_plan
from .split_stereo import validate_groups

RULES=dict(grid_m=.4,min_area_m2=.01,max_edge_m=.15,max_probe_m=.06,samples=256,
           median_m=.04,p90_m=.10,shift_m=.15,max_conflict=.10,min_b_cells=3,
           cell_m=.05,b_voxel_m=.02,depth_tolerance_m=.035)


def connected_cells(x,faces,labels,width):
    """Separate cells and section owners, and split unconnected surfaces in each."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    n=len(faces)
    centres=x[faces].mean(1)
    cells=np.floor(centres/width).astype(np.int64)
    edge=np.sort(faces[:,[[0,1],[1,2],[2,0]]],axis=2).reshape(-1,2)
    key=edge[:,0].astype(np.int64)*(int(faces.max())+1)+edge[:,1]
    order=np.argsort(key)
    shared=np.diff(key[order])==0
    a,b=order[:-1][shared]//3,order[1:][shared]//3
    link=(labels[a]==labels[b])&(cells[a]==cells[b]).all(1)
    graph=coo_matrix((np.ones(int(link.sum())),(a[link],b[link])),shape=(n,n))
    return connected_components(graph,directed=False)[1]


def verify(split,out):
    r=read(out/'lock.json')
    require(r['selection']==sha(split/'selection.json') and
            r['fusion']==sha(split/'A/fused.ply') and
            r['training']==sha(split/'A/result.json') and r['rules']==RULES and
            all(sha(out/name)==h for name,h in r['files'].items()),'Changed A inputs, mesh, rules or samples')
    return r


def lock(trial,split,out,sections,exe,reserve):
    from scipy.spatial import cKDTree
    require(not out.exists() and not out.resolve().is_relative_to(trial.resolve()) and
            shutil.which(exe) and reserve>=0 and
            shutil.disk_usage(next(p for p in out.resolve().parents if p.exists())).free/2**30>reserve+2,
            'Need COLMAP, scratch space and fresh output')
    sel=read(split/'selection.json')
    prospective=not (split/'B').exists()
    bank=trial/'bank'
    a=split/'A'
    record=read(a/'result.json')
    available={g['id'] for g in load_plan(trial/'plan',bank)}
    frame=sel['frame']
    sections=sorted(set(sections))
    require(sections and set(sections)<=available & set(sel['groups']),'Check section ownership')
    require(record['selection']==sha(split/'selection.json') and record['fused']==sha(a/'fused.ply')
            and record['bank']==sha(a/'high/bank.json') and sel['bank']==sha(bank/'bank.json')
            and frame==read(trial/'merged/merge.json')['transform'],'Changed training data')
    registry=read(bank/'inputs.json')['photos']
    require(validate_groups(sel['groups'],registry)==sel['names'] and
            read(a/'high/inputs.json')['photos']=={n:registry[n] for n in sel['names']['A']},
            'Unexpected split membership')
    verify_poses(trial,a,dict(groups={'set':dict(views=sel['names']['A'])}))
    region=owner(trial)
    pts=oriented(a/'fused.ply')
    pts=pts[np.linalg.norm(pts['normal'],axis=1)>.5]
    pts['xyz']=pts['xyz']@np.asarray(frame['rotation'])*frame['scale']+frame['offset']
    pts['normal']=pts['normal']@np.asarray(frame['rotation'])
    pts=voxel(pts,.023)
    inside=np.isin(region(pts['xyz']),sections)
    require(inside.sum()>=30,'Insufficient training surface')
    halo=cKDTree(pts['xyz'][inside]).query(pts['xyz'],distance_upper_bound=.3,workers=4)[0]
    pts=pts[np.isfinite(halo)]
    pts=pts[cKDTree(pts['xyz']).query(pts['xyz'],k=[6],workers=4)[0][:,0]<=.069]
    require(len(pts)>=30,'Insufficient connected measurements')
    out.mkdir(parents=True)
    with (out/'dense.ply').open('xb') as stream:
        stream.write(HEADER.format(len(pts)).encode('ascii'))
        pts.tofile(stream)
    command(exe,out/'poisson.log',reserve,'poisson_mesher',input_path=out/'dense.ply',
            output_path=out/'candidate.ply',**{'PoissonMeshing.depth':9,
            'PoissonMeshing.trim':6,'PoissonMeshing.num_threads':4})
    x,c,f=get_mesh(out/'candidate.ply')
    worst,edge,area=measure(x,f,pts['xyz'],1.,4)
    labels=region(x[f].mean(1))
    good=screen(worst,edge,area,RULES['max_probe_m'],RULES['max_edge_m'])&np.isin(labels,sections)
    require(good.any(),'No supported surfaces')
    ids=np.flatnonzero(good)
    group=connected_cells(x,f[ids],labels[ids],RULES['grid_m'])
    keep=np.bincount(group,weights=area[ids])[group]>=RULES['min_area_m2']
    ids=ids[keep]
    _,group=np.unique(group[keep],return_inverse=True)
    group=group.ravel()
    require(len(group)>0,'No area-supported components')
    order=np.argsort(group,kind='stable')
    parts=np.split(ids[order],np.cumsum(np.bincount(group))[:-1])
    tests=[sample(x,f[q],RULES['samples'],361+i) for i,q in enumerate(parts)]
    xyz,normals=map(np.stack,zip(*tests))
    names=np.asarray([labels[idx[0]] for idx in parts])
    weights=np.bincount(group,weights=area[ids])
    np.savez_compressed(out/'test.npz',xyz=xyz,normals=normals,sections=names,
            area=weights,group=group,ids=ids)
    save_mesh(out/'surface.ply',x,c,f[ids])
    glb(out/'surface.glb',*get_mesh(out/'surface.ply'),4)
    result={k:dict(cells=int((names==k).sum()),area_m2=float(weights[names==k].sum()),
                   faces=int((labels[ids]==k).sum()),screened_area_m2=float(area[good&(labels==k)].sum()))
            for k in sections}
    require(not prospective or not (split/'B').exists(),'B opened during lock')
    write(out/'lock.json',dict(prospective=prospective,selection=record['selection'],rules=RULES,
         sections=result,training=sha(a/'result.json'),fusion=record['fused'],frame=frame,
         plan=sha(trial/'plan/sections.json'),code=sha(Path(__file__)),
         files={p.name:sha(p) for p in out.iterdir()}))
    verify(split,out)
    print('A locked',result,sha(out/'lock.json'),flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('trial','split','out'):
        p.add_argument(key,type=Path)
    p.add_argument('--sections',nargs='+',required=True)
    p.add_argument('--colmap',default='colmap')
    p.add_argument('--reserve-gib',type=float,default=50.)
    from .storage import parse_paths
    a=parse_paths(p)
    lock(a.trial,a.split,a.out,a.sections,a.colmap,a.reserve_gib)


if __name__=='__main__':
    main()

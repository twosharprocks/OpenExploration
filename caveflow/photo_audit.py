"""Audit surface proposals using disjoint stereo measurements in one fixed frame."""
import argparse
from pathlib import Path
import shutil
import subprocess
import numpy as np
from .photo_checks import tracks, paired_points, sample, profile, evaluate
from .split_stereo import validate_groups
from .whole import oriented, voxel
from .recovery_mesh import read, write, sha, get_mesh, votes, owner, verify_poses
from .refine_evidence import require
from .sections import load_plan

WORKER=Path(__file__).resolve().parent/'blender_tools/measure_photo_pairs.py'
if not WORKER.is_file():
    WORKER=Path(__file__).resolve().parents[1]/'tools/measure_photo_pairs.py'


def inputs(trial,split):
    selection=read(split/'selection.json')
    bank=trial/'bank'
    source=read(bank/'bank.json')
    require(sha(bank/'bank.json')==selection['bank'] and sha(bank/'inputs.json')==source['inputs']
            and read(trial/'merged/merge.json')['transform']==selection['frame'],'Changed camera bank or frame')
    photos=read(bank/'inputs.json')['photos']
    names=validate_groups(selection['groups'],photos)
    require(names==selection['names'],'Changed selection')
    for key,chosen in names.items():
        d=split/key
        meta=read(d/'result.json')
        high=d/'high'
        depth=read(high/'bank.json')
        require(meta['selection']==sha(split/'selection.json') and
                sha(d/'fused.ply')==meta['fused'] and sha(high/'bank.json')==meta['bank'] and
                not depth['missing'] and sha(high/'inputs.json')==depth['inputs'] and
                read(high/'inputs.json')['photos']=={n:photos[n] for n in chosen} and
                all(sha(high/'sparse'/f)==h for f,h in depth['sparse'].items()),
                'Changed stereo evidence '+key)
        verify_poses(trial,d,dict(groups={'all':dict(views=chosen)}))
    return selection


def cloud(path,frame):
    point=oriented(path)
    length=np.linalg.norm(point['normal'],axis=1)
    point=point[length>.5]
    point['xyz']=point['xyz']@frame['rotation']*frame['scale']+frame['offset']
    point['normal']=(point['normal']/length[length>.5,None])@frame['rotation']
    return voxel(point,.02)


def evidence(trial,split,out):
    import pycolmap
    selection=inputs(trial,split)
    frame=selection['frame']
    regions=owner(trial)
    lookup={n:k for k,names in selection['names'].items() for n in names}
    sparse=tracks(pycolmap.Reconstruction(trial/'bank/sparse'),lookup,frame)
    track_labels=regions(sparse[:,:3])
    clouds=[cloud(split/k/'fused.ply',frame) for k in 'AB']
    x,y=clouds
    i,j=paired_points(x['xyz'],y['xyz'],x['normal'],y['normal'])
    require(len(i)>0,'No common support between splits')
    a,b=x['xyz'][i].astype(float),y['xyz'][j].astype(float)
    labels=regions((a+b)/2)
    np.savez(out/'pairs.npz',A=a,B=b,labels=labels)
    np.savez(out/'tracks.npz',data=sparse,labels=track_labels)
    print('Independent triangulations',len(sparse),'paired cells',len(labels),flush=True)
    return selection,clouds,labels,sparse,track_labels


def measure(out,base,patches,blender):
    spec={k:dict(path=str(p.resolve()),sha=sha(p)) for k,p in dict(_baseline=base,**patches).items()}
    write(out/'measure.json',spec)
    cmd=[blender,'--background','--factory-startup','--disable-autoexec','--python-exit-code','1',
         '--python',str(WORKER),'--',str(out.resolve())]
    with (out/'blender.log').open('xb') as stream:
        subprocess.run(cmd,stdout=stream,stderr=subprocess.STDOUT,check=True)
    return dict(np.load(out/'distances.npz',allow_pickle=False))


def holdout(controls,split,second,out):
    from scipy.spatial import cKDTree
    record=read(controls/'frozen.json')
    require(record['samples']==sha(controls/'samples.npz') and
            record['first']==sha(split/'A/fused.ply') and
            record['selection']==sha(split/'selection.json'),'Wrong controls or stereo run')
    arr=np.load(controls/'samples.npz')
    x,n,labels=arr['x'],arr['n'],arr['labels']
    tree=cKDTree(second['xyz'])
    dist=np.stack([tree.query(x+n*offset,workers=4)[0] for offset in (0.,.15,-.15)])
    np.savez(out/'holdout.npz',dist=dist,labels=labels)
    def stats(mask):
        z=dist[:,mask]
        return dict(n=z.shape[1],matched=(z<=.10).sum(1).tolist(),
                    exclusive=int(((z[0]<=.10)&(z[1]>.10)&(z[2]>.10)).sum()))
    return dict(frozen=sha(controls/'frozen.json'),total=stats(slice(None)),
                groups={k:stats(labels==k) for k in np.unique(labels)})


def patch_checks(split,clouds,patches,selection,distances,labels,out):
    from scipy.spatial import cKDTree
    trees=[cKDTree(p['xyz']) for p in clouds]
    xyz=[]
    normals=[]
    for name,path in patches.items():
        v,_,f=get_mesh(path)
        p,n=sample(v,f)
        xyz.append(p)
        normals.append(n)
    pts=np.concatenate(xyz)
    offsets=np.concatenate(normals)*.15
    checks=np.array([[t.query(loc,workers=4)[0] for t in trees]
                    for loc in (pts,pts+offsets,pts-offsets)])
    depth=np.array([votes(pts,split/k/'high',selection['frame'],tolerance=.035) for k in 'AB'])
    np.savez_compressed(out/'proof.npz',checks=checks,depth=depth,xyz=pts,patches=list(patches))
    result={}
    start=0
    for k,p in zip(patches,xyz):
        sl=slice(start,start+len(p))
        hit,veto,_=depth[:,:,sl].sum(axis=0)
        conflict=(veto>np.maximum(1,hit))
        stats=evaluate(checks[0,:,sl],checks[1:,:,sl],distances['_baseline'][:,labels==k],
                       distances[k],conflict.mean())
        stats['both_depth_fraction']=float((depth[:,0,sl].min(axis=0)>0).mean())
        result[k]=stats
        print(k,stats['status'],stats['paired_gain'],flush=True)
        start+=len(p)
    return result


def run(args):
    trial,split,out=args.trial.resolve(),args.split.resolve(),args.out.resolve()
    require(not out.exists() and not any(out.is_relative_to(p) for p in (trial,split,args.base.resolve().parent)),
            'Choose a new directory separate from inputs')
    require(shutil.which(args.blender) and args.reserve_gib>=0 and
            shutil.disk_usage(next(p for p in out.parents if p.exists())).free/2**30>=args.reserve_gib+2,
            'Check Blender and disk reserve')
    allowed={r['id'] for r in load_plan(trial/'plan',trial/'bank')}
    manifest=read(args.patches)
    provenance=args.patches.parent/'targets.json'
    if provenance.exists():
        binding=read(provenance)
        require(binding['targets']==read(split/'selection.json')['targets'] and
                binding['manifest']==sha(args.patches),'Mismatch between targets and proposals')
    require(manifest and set(manifest)<=allowed and all(k.isalnum() for k in manifest),'Invalid patch groups')
    patches={k:(args.patches.parent/r['file']).resolve() for k,r in manifest.items()}
    require(all(p.suffix.lower()=='.ply' and sha(p)==manifest[k]['sha'] for k,p in patches.items()),
            'Patch identity mismatch')
    out.mkdir(parents=True)
    sel,clouds,labels,sparse,track_labels=evidence(trial,split,out)
    controls=args.controls or split/'controls'
    withheld=holdout(controls,split,clouds[1],out)
    distances=measure(out,args.base,patches,args.blender)
    result=patch_checks(split,clouds,patches,sel,distances,labels,out)
    baseline=distances['_baseline']
    summary={}
    for k in sorted(allowed):
        vals=sparse[track_labels==k]
        mask=labels==k
        summary[k]=dict(camera_error_m=profile(vals[:,3]),pixel_error=profile(vals[:,4]),
                        paired_cells=int(mask.sum()),covered=int((baseline[:,mask]<=.10).all(axis=0).sum()))
    write(out/'audit.json',dict(sections=summary,patches=result,counts={k:len(v) for k,v in sel['names'].items()},
          selection=sha(split/'selection.json'),model=sha(args.base),manifest=sha(args.patches),
          sources={k:sha(split/k/'result.json') for k in 'AB'},
          evidence={p.name:sha(p) for p in out.iterdir() if p.is_file()},
          modules={p.name:sha(p) for p in [Path(__file__),Path(__file__).with_name('photo_checks.py'),WORKER]},
          held_out=withheld,shared_registration=True,automatic_application=False))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('trial','split','base','patches','out'):
        p.add_argument(n,type=Path)
    p.add_argument('--blender',default='blender')
    p.add_argument('--controls',type=Path)
    p.add_argument('--reserve-gib',type=float,default=50.)
    from .storage import parse_paths
    run(parse_paths(p))


if __name__=='__main__':
    main()

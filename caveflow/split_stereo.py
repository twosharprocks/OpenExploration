"""Build two image-disjoint depth and fusion sets in a fixed registration."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import numpy as np
from .__main__ import sha, write
from .depth_bank import command
from .recovery import project, choose, subset
from .recovery_mesh import read
from .refine_evidence import require
from .sections import load_plan


def folds(cameras):
    """Balance neighbouring filenames within each physical camera."""
    result={}
    for i,key in enumerate(sorted(cameras)):
        for j,name in enumerate(sorted(cameras[key])):
            require(name not in result,'Duplicate image identifier')
            result[name]='AB'[(i+j)%2]
    return result


def validate_groups(groups,photos):
    a,b=({name for group in groups.values() for name in group[k]} for k in 'AB')
    require(min(len(a),len(b))>=5 and not a&b,'Need disjoint stereo sets')
    require(not {photos[n] for n in a}&{photos[n] for n in b},'Same image bytes in both sets')
    return dict(A=sorted(a),B=sorted(b))


def select(bank,frame,targets,budget):
    import pycolmap
    rec=pycolmap.Reconstruction(bank/'sparse')
    cams={}
    tracks={}
    for im in rec.images.values():
        cams.setdefault(im.camera_id,[]).append(im.name)
        tracks[im.name]={p.point3D_id for p in im.get_observation_points2D()}
    side=folds(cams)
    groups={}
    s=frame['scale']
    for name,xyz in targets.items():
        require(name.isalnum() and xyz.ndim==2 and xyz.shape[1]==3 and len(xyz) and
                np.isfinite(xyz).all(),'Invalid section targets')
        native=(xyz-frame['offset'])@np.asarray(frame['rotation']).T/s
        scores=dict(A={},B={})
        for i in sorted(rec.reg_image_ids()):
            im=rec.images[i]
            cam=im.camera
            require(cam.model.name=='PINHOLE','Use undistorted selection cameras')
            d=np.linalg.norm(native-im.projection_center(),axis=1)*s
            ids=np.flatnonzero((d>=.25)&(d<=4))
            if not len(ids):
                continue
            sel,uv,z=project(native[ids],im.cam_from_world().matrix(),cam.params,[cam.width,cam.height])
            if not len(sel):
                continue
            row=np.zeros(len(xyz))
            row[ids[sel]]=1/np.maximum(1.,d[ids[sel]])
            scores[side[im.name]][im.name]=row
        groups[name]={k:choose(scores[k],tracks,budget) for k in 'AB'}
    return groups


def build(args,flags=()):
    trial,out=args.trial.resolve(),args.out.resolve()
    bank=trial/'bank'
    native=args.registered.resolve()
    photos=args.photos.resolve()
    exe=shutil.which(args.colmap)
    require(exe and 320<=args.edge<=4096 and 6<=args.budget<=100 and args.reserve_gib>=0,
            'Check executable, budget, edge and reserve')
    require(not out.exists() and all(not out.is_relative_to(p) for p in (trial,native,photos)),
            'Select a new work directory outside inputs')
    plan=load_plan(trial/'plan',bank)
    basis=read(bank/'bank.json')
    require(sha(bank/'inputs.json')==basis['inputs'],'Changed bank inputs')
    inputs=read(bank/'inputs.json')
    require(all(sha(native/k)==v for k,v in inputs['model'].items()),'Registration mismatch')
    frame=read(trial/'merged/merge.json')['transform']
    with np.load(args.targets,allow_pickle=False) as targets:
        require(set(targets.files)<={p['id'] for p in plan},'Unknown section')
        groups=select(bank,frame,targets,args.budget)
    names=validate_groups(groups,inputs['photos'])
    estimate=6+sum(map(len,names.values()))*args.edge**2*40/2**30
    print({k:len(n) for k,n in names.items()},round(estimate,2),'GiB estimated peak',flush=True)
    if not args.run:
        return
    require(shutil.disk_usage(next(d for d in out.parents if d.exists())).free/2**30>=args.reserve_gib+estimate,
            'Insufficient free space')
    for name in names['A']+names['B']:
        p=photos/name
        require(p.resolve().is_relative_to(photos) and sha(p)==inputs['photos'][name],'Changed image '+name)
    out.mkdir(parents=True)
    write(out/'selection.json',dict(groups=groups,names=names,edge=args.edge,bank=sha(bank/'bank.json'),
         targets=sha(args.targets),frame=frame,code=sha(Path(__file__)),scratch_gib=estimate))
    for key,chosen in names.items():
        dest=out/key
        subset(native,dest/'native',chosen,1.)
        subprocess.run([sys.executable,'-B','-m','caveflow.depth_bank',str(dest/'native'),str(photos),
            str(dest/'high'),'--edge',str(args.edge),'--colmap',exe,'--reserve-gib',str(args.reserve_gib+4),
            '--run',*flags],check=True)
        finish(dest,chosen,inputs,exe,args.reserve_gib)
        if key=='A':
            from .photo_controls import freeze
            freeze(trial,out,out/'controls')


def finish(dest,chosen,inputs,exe,reserve):
    high=dest/'high'
    require(read(high/'inputs.json')['photos']=={n:inputs['photos'][n] for n in chosen},
            'Stereo subset mismatch')
    require(set((high/'stereo/fusion.cfg').read_text().splitlines())==set(chosen),
            'Unexpected fusion members')
    command(exe,dest/'fusion.log',reserve,'stereo_fusion',workspace_path=high,
            input_type='photometric', output_path=dest/'fused.ply',
            **{'StereoFusion.min_num_pixels':3,'StereoFusion.num_threads':4})
    write(dest/'result.json',dict(bank=sha(high/'bank.json'),fused=sha(dest/'fused.ply'),
          selection=sha(dest.parent/'selection.json')))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('trial','registered','photos','targets','out'):
        p.add_argument(name,type=Path)
    p.add_argument('--colmap',default='colmap')
    p.add_argument('--edge',type=int,default=800)
    p.add_argument('--budget',type=int,default=16)
    p.add_argument('--reserve-gib',type=float,default=50.)
    p.add_argument('--run',action='store_true')
    from .storage import child_flags, parse_paths
    args, storage=parse_paths(p, raw="photos", with_layout=True)
    build(args,child_flags(storage))


if __name__=='__main__':
    main()

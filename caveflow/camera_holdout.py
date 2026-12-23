"""Split by physical stream and reconstruct features from that stream alone."""
import argparse
from pathlib import Path
import shutil
import numpy as np
from .depth_bank import command
from .recovery_mesh import read, write, sha
from .refine_evidence import require
from .sections import load_plan
from .split_stereo import validate_groups


def partition(sections, requested, cameras, photos, streams, margin):
    require(len(streams)==2 and len(set(streams))==2 and margin>=0,
            'Use distinct camera IDs with a nonnegative margin')
    require(requested and len(set(requested))==len(requested)
            and set(requested)<={r['id'] for r in sections},'Unknown or repeated section')
    sequences = {s:sorted(n for n,c in cameras.items() if c==cam)
                 for s,cam in zip('AB',streams)}
    groups = {}
    for row in sections:
        if row['id'] not in requested:
            continue
        relevant = set(row['core']+row['overlap'])
        groups[row['id']] = {}
        for side,seq in sequences.items():
            indices = [i for i,n in enumerate(seq) if n in relevant]
            require(len(indices)>=5,'Insufficient section coverage in camera '+side)
            groups[row['id']][side] = seq[max(0,min(indices)-margin):max(indices)+margin+1]
    names = validate_groups(groups,photos)
    return groups,names


def prepare(trial,registered,out,sections,streams,margin,edge):
    import pycolmap
    bank = trial/'bank'
    registry = read(bank/'inputs.json')
    require(sha(bank/'inputs.json')==read(bank/'bank.json')['inputs'] and
            all(sha(registered/k)==h for k,h in registry['model'].items()), 'Changed source model')
    rec = pycolmap.Reconstruction(registered)
    ids = {rec.images[i].name:rec.images[i].camera_id for i in rec.reg_image_ids()}
    groups,names = partition(load_plan(trial/'plan',bank),sections,ids,registry['photos'],streams,margin)
    require(480<=edge<=2000 and not out.exists() and not out.resolve().is_relative_to(trial.resolve()),
            'Use fresh output outside the trial and check image size')
    estimate = 8+sum(map(len,names.values()))*edge**2*60/2**30
    require(shutil.disk_usage(next(t for t in out.resolve().parents if t.exists())).free/2**30>50+estimate,
            'Insufficient free space')
    out.mkdir(parents=True)
    write(out/'selection.json',dict(bank=sha(bank/'bank.json'),plan=sha(trial/'plan/sections.json'),
          frame=read(trial/'merged/merge.json')['transform'],names=names,groups=groups,
          streams=dict(zip('AB',streams)),margin=margin,edge=edge,scratch_gib=estimate,code=sha(Path(__file__))))
    print({s:len(n) for s,n in names.items()},round(estimate,1),'GiB allowance')


def build(trial,registered,photos,out,side,exe):
    import pycolmap
    info = read(out/'selection.json')
    bank = trial/'bank'
    reg = read(bank/'inputs.json')
    dest = out/side
    require(exe and side in ('A','B') and not dest.exists() and
            all(not out.resolve().is_relative_to(p.resolve()) for p in [trial,registered,photos]) and
            info['bank']==sha(bank/'bank.json') and sha(bank/'inputs.json')==read(bank/'bank.json')['inputs']
            and all(sha(registered/k)==h for k,h in reg['model'].items()) and
            validate_groups(info['groups'],reg['photos'])==info['names'] and
            info['streams']['A']!=info['streams']['B'], 'Check sources and split')
    if side=='B':
        from .camera_freeze import verify
        verify(out)
        write(out/'release.json',dict(lock=sha(out/'frozen.json'),selection=sha(out/'selection.json')))
    rec = pycolmap.Reconstruction(registered)
    for s,chosen in info['names'].items():
        require(all(rec.find_image_with_name(n).camera_id==info['streams'][s] for n in chosen),
                'Cross-stream image')
    chosen = info['names'][side]
    for n in chosen:
        require((photos/n).resolve().is_relative_to(photos.resolve()) and
                sha(photos/n)==reg['photos'][n] and '\n' not in n and '\r' not in n,'Check source '+n)
    cam = rec.cameras[info['streams'][side]]
    dest.mkdir()
    listing = dest/'images.txt'
    listing.write_text(''.join(n+'\n' for n in chosen),encoding='utf-8')
    db = dest/'features.db'
    command(exe,dest/'extract.log',53,'feature_extractor',database_path=db,image_path=photos,
        image_list_path=listing,**{'ImageReader.camera_model':cam.model_name,
        'ImageReader.camera_params':','.join(map(str,cam.params)),'ImageReader.single_camera':1,
        'FeatureExtraction.num_threads':4,'SiftExtraction.max_num_features':6000})
    command(exe,dest/'match.log',53,'sequential_matcher',database_path=db,
        **{'SequentialMatching.overlap':10,'SequentialMatching.quadratic_overlap':0,
        'SequentialMatching.loop_detection':0,'FeatureMatching.num_threads':4})
    database = pycolmap.Database.open(db)
    fresh = pycolmap.Reconstruction()
    try:
        images = database.read_all_images()
        cameras = database.read_all_cameras()
        require(len(cameras)==1 and sorted(im.name for im in images)==chosen and
                np.allclose(cameras[0].params,cam.params,rtol=0,atol=1e-9), 'Wrong extraction membership')
        fresh.add_camera_with_trivial_rig(cameras[0])
        for im in images:
            pose = rec.find_image_with_name(im.name).cam_from_world()
            frame = pycolmap.Image(name=im.name,image_id=im.image_id,camera_id=im.camera_id)
            fresh.add_image_with_trivial_frame(frame,pose)
    finally:
        database.close()
    require(fresh.num_points3D()==0 and fresh.is_valid(), 'Pose input must be empty of tracks')
    poses = dest/'poses'
    poses.mkdir()
    fresh.write_binary(poses)
    native = dest/'native'
    native.mkdir()
    command(exe,dest/'triangulate.log',53,'point_triangulator',database_path=db,image_path=photos,
            input_path=poses,output_path=native,clear_points=1,refine_intrinsics=0,
            **{'Mapper.num_threads':4,'Mapper.ba_refine_focal_length':0,'Mapper.ba_refine_extra_params':0})
    model = pycolmap.Reconstruction(native)
    require(model.num_points3D()>0 and sorted(model.images[i].name for i in model.reg_image_ids())==chosen,
            'Incomplete fresh triangulation')
    for n in chosen:
        require(np.allclose(model.find_image_with_name(n).cam_from_world().matrix(),
                            rec.find_image_with_name(n).cam_from_world().matrix(),rtol=0,atol=1e-9),
                'Changed camera pose')
    write(dest/'fresh.json',dict(selection=sha(out/'selection.json'),camera=info['streams'][side],
          images=len(chosen),points=model.num_points3D(),db=sha(db),code=sha(Path(__file__)),
          native={p.name:sha(p) for p in native.glob('*.bin')}))
    print(side,len(chosen),'photos',model.num_points3D(),'fresh points',flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('stage',choices=['plan','A','B'])
    for name in ('trial','registered','photos','out'):
        p.add_argument(name,type=Path)
    p.add_argument('--sections',nargs='+')
    p.add_argument('--streams',nargs=2,type=int)
    p.add_argument('--edge',type=int,default=960)
    p.add_argument('--margin',type=int,default=18)
    p.add_argument('--colmap',default='colmap')
    from .storage import parse_paths
    a=parse_paths(p, raw="photos")
    if a.stage=='plan':
        require(a.streams and a.sections and not a.out.resolve().is_relative_to(a.photos.resolve())
                and not a.out.resolve().is_relative_to(a.registered.resolve()),'Specify streams, sections and fresh output')
        prepare(a.trial,a.registered,a.out,a.sections,a.streams,a.margin,a.edge)
    else:
        build(a.trial.resolve(),a.registered.resolve(),a.photos.resolve(),a.out.resolve(),a.stage,shutil.which(a.colmap))

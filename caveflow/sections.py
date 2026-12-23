"""Divide a fixed COLMAP model into overlapping photographic workspaces."""
import argparse
from pathlib import Path
import json
import shutil
import numpy as np
from .__main__ import sha, write
from .depth_bank import command


def divide(positions, tracks, size=100, extra=25, shared=8):
    """Spatially split disjoint owner sets and add high co-visibility neighbours."""
    if (not 4 <= size <= 500 or not 0 <= extra <= size or shared < 1
            or len(positions)<4 or positions.keys()!=tracks.keys()):
        raise ValueError('Invalid membership or section limits')
    def split(keys):
        x=np.stack([positions[k] for k in keys])
        if x.shape!=(len(keys),3) or not np.isfinite(x).all():
            raise ValueError('Expected finite observation centres')
        if len(keys)<=size:
            return [sorted(keys)]
        axis=np.linalg.eigh(np.cov(x.T))[1][:,-1]
        if axis[np.argmax(abs(axis))]<0:
            axis=-axis
        ordered=[keys[i] for i in np.argsort(x@axis,kind='stable')]
        mid=len(keys)//2
        return split(ordered[:mid])+split(ordered[mid:])

    groups=split(sorted(positions))
    owners={k:i for i,g in enumerate(groups) for k in g}
    output=[]
    for i,g in enumerate(groups):
        seen=set().union(*(tracks[k] for k in g))
        pool={k:tracks[k]&seen for k in tracks if owners[k]!=i}
        pool={k:v for k,v in pool.items() if len(v)>=shared}
        add=[]
        # Increase track diversity and give each overlapping side a turn.
        touched=set()
        counts={}
        for _ in range(min(extra,len(pool))):
            def score(k):
                hit=pool[k]
                return (len(hit)+2*len(hit-touched))/(1+counts.get(owners[k],0))**.6
            choice=max(sorted(pool),key=score)
            touched.update(pool.pop(choice))
            counts[owners[choice]]=counts.get(owners[choice],0)+1
            add.append(choice)
        output.append(dict(id=f's{i:03}',core=g,overlap=add))
    return output


def plan(model, out, size, extra, shared):
    import pycolmap as pc
    if out.exists() or out.is_relative_to(model):
        raise ValueError('Use a new directory outside the model')
    s=pc.Reconstruction(model)
    pos,tracks={},{}
    xyz={k:pt.xyz.copy() for k,pt in s.points3D.items()}
    for i in sorted(s.reg_image_ids()):
        im=s.images[i]
        ids={im.point2D(j).point3D_id for j in im.get_observation_point2D_idxs()}
        if not ids:
            raise ValueError('Unconstrained camera '+im.name)
        centre=im.projection_center()
        pos[im.name]=.5*(centre+np.median([xyz[k] for k in sorted(ids)],axis=0))
        tracks[im.name]=ids
    groups=divide(pos,tracks,size,extra,shared)
    out.mkdir(parents=True)
    write(out/'sections.json',dict(sections=groups,source={v.name:sha(v) for v in model.glob('*.bin')},
          code=sha(Path(__file__)),size=size,extra=extra,shared=shared))
    print(len(groups),'sections covering',len(pos),'cameras')


def load_plan(plan, bank):
    info=json.loads((plan/'sections.json').read_bytes())
    if not info['source'] or info['source']!={v.name:sha(v) for v in (bank/'sparse').glob('*.bin')}:
        raise ValueError('Plan does not match depth bank')
    return info['sections']


def fuse(bank, plan, output, colmap, reserve, only=None, core_only=False):
    import pycolmap as pc
    from concurrent.futures import ThreadPoolExecutor
    if not 0<=reserve<100000 or output.is_relative_to(bank) or output.is_relative_to(plan):
        raise ValueError('Use a separate local output and specify a reserve')
    exe=shutil.which(colmap)
    if not exe:
        raise ValueError('COLMAP executable required')
    groups=load_plan(plan, bank)
    if only and not set(only)<={g['id'] for g in groups}:
        raise ValueError('Unknown section')
    receipt=json.loads((bank/'bank.json').read_bytes())
    if receipt['inputs']!=sha(bank/'inputs.json') or receipt['missing']:
        raise ValueError('Incomplete depth bank or changed inputs')
    output.mkdir(exist_ok=True,parents=True)
    def verify(n):
        for q,h in zip(['depth_maps','normal_maps'],receipt['maps'][n],strict=True):
            if sha(bank/'stereo'/q/(n+'.photometric.bin'))!=h:
                raise ValueError('Changed map '+n)
    for g in groups:
        if only and g['id'] not in only:
            continue
        key=g['id']
        if not key.isalnum():
            raise ValueError('Invalid section ID')
        folder=output/key
        if folder.exists() and any(p.is_file() for p in folder.rglob('*')):
            raise ValueError('Existing trial. Use --only for untouched sections')
        names=sorted(g['core']+([] if core_only else g['overlap']))
        if (not set(names)<=receipt['maps'].keys() or len(set(names))!=len(names)
                or any(not (bank/'images'/k).resolve().is_relative_to(bank/'images') for k in names)):
            raise ValueError('Bad membership')
        if shutil.disk_usage(output).free<(reserve+2)*2**30:
            raise ValueError('Reserve reached')
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(verify,names))
        folder.mkdir(exist_ok=True)
        # Read-only, local links into our own derived workspace. Never link field originals.
        for n in names:
            for q,tail in [('images',''),('stereo/depth_maps','.photometric.bin'),
                           ('stereo/normal_maps','.photometric.bin')]:
                target=folder/q/(n+tail)
                target.parent.mkdir(exist_ok=True,parents=True)
                src=bank/q/(n+tail)
                try:
                    target.hardlink_to(src)
                except OSError:
                    if shutil.disk_usage(folder).free < (reserve+1)*2**30+src.stat().st_size:
                        raise ValueError('Insufficient space for local link fallback')
                    with src.open('rb') as fi, target.open('xb') as fo:
                        shutil.copyfileobj(fi,fo,1024*1024)
                    if sha(target)!=sha(src):
                        raise ValueError('Copy mismatch')
        (folder/'stereo/fusion.cfg').write_text('\n'.join(names)+'\n',encoding='utf-8')
        # COLMAP's image subsetter keeps every registered pose in its original frame.
        s=pc.Reconstruction(bank/'sparse')
        keep=set(names)
        excluded=sorted(im.name for im in s.images.values() if im.has_pose and im.name not in keep)
        before={im.name:im.projection_center() for im in s.images.values() if im.has_pose and im.name in keep}
        del s
        (folder/'exclude.txt').write_text('\n'.join(excluded)+'\n',encoding='utf-8')
        sub=folder/'sparse'
        sub.mkdir()
        if excluded:
            command(exe,folder/'subset.log',reserve,'image_deleter',input_path=bank/'sparse',
                    output_path=sub,image_names_path=folder/'exclude.txt')
        else:
            for v in (bank/'sparse').glob('*.bin'):
                shutil.copyfile(v, sub/v.name)
        s=pc.Reconstruction(sub)
        if s.num_reg_images()!=len(names) or any(not np.allclose(im.projection_center(),before[im.name],
                rtol=0,atol=1e-10) for im in s.images.values() if im.has_pose):
            raise ValueError('Pose mismatch')
        del s
        cloud=folder/'fused.ply'
        print('Fusion',key,len(names),flush=True)
        command(exe,folder/'fusion.log',reserve,'stereo_fusion',workspace_path=folder,
                input_type='photometric',output_path=cloud,**{'StereoFusion.min_num_pixels':3,
                'StereoFusion.num_threads':4})
        write(folder/'run.json',dict(bank=sha(bank/'bank.json'),plan=sha(plan/'sections.json'),
              core_only=core_only,views=names,cloud=sha(cloud),code=sha(Path(__file__))))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('bank',type=Path)
    p.add_argument('plan',type=Path)
    p.add_argument('--size',type=int,default=100)
    p.add_argument('--extra',type=int,default=25)
    p.add_argument('--shared',type=int,default=8)
    p.add_argument('--fuse',type=Path,help='Run an existing plan into a new local folder')
    p.add_argument('--only',nargs='+')
    p.add_argument('--core-only',action='store_true')
    p.add_argument('--reserve-gib',type=float)
    p.add_argument('--colmap',default='colmap')
    from .storage import parse_paths
    a=parse_paths(p, writes="plan fuse")
    if a.fuse:
        if a.reserve_gib is None:
            p.error('Specify --reserve-gib')
        fuse(a.bank.resolve(),a.plan.resolve(),a.fuse.resolve(),a.colmap,a.reserve_gib,a.only,a.core_only)
    else:
        plan(a.bank.resolve()/'sparse',a.plan.resolve(),a.size,a.extra,a.shared)


if __name__=='__main__':
    main()

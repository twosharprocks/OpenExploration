"""Extend a registered photographic survey through intermediate camera streams."""
import argparse
from pathlib import Path
import shutil
import sqlite3

import numpy as np

from .depth_bank import command
from .recovery_mesh import read, sha, write
from .refine_evidence import require
from .stream_check import run as validate


def plan(spec):
    """Use coarse positions to nominate pairs only. Avoid unrequested optical links."""
    groups = spec['streams']
    anchor = spec['anchor']
    width = spec.get('window',10)
    neighbours = spec.get('neighbours',13)
    require(anchor in groups and len(groups)>=2 and type(width) is int and 1<=width<=100
            and type(neighbours) is int and 1<=neighbours<=100,'Check stream settings')
    names, hashes, pairs = set(), set(), set()
    for k,views in groups.items():
        require(k.isalnum() and len(views)>=2,'Use distinct stream IDs and at least two views each')
        for n,r in views.items():
            require(n and not any(c.isspace() for c in n) and not Path(n).anchor
                    and '..' not in Path(n).parts and n not in names and r['sha'] not in hashes
                    and np.shape(r['center'])==(3,) and np.isfinite(r['center']).all(),
                    'Duplicate image or invalid view')
            names.add(n)
            hashes.add(r['sha'])
        if k!=anchor:
            seq=list(views)
            for j,n in enumerate(seq):
                pairs.update((n,m) for m in seq[j+1:j+1+width])
    for a,b in spec['links']:
        require(a!=b and a in groups and b in groups,'Invalid camera pair')
        for n,x in groups[a].items():
            candidates=sorted(groups[b],key=lambda m:np.linalg.norm(
                np.subtract(x['center'],groups[b][m]['center'])))
            pairs.update((n,m) for m in candidates[:neighbours])
    require(pairs and not any((b,a) in pairs for a,b in pairs),'Empty or duplicated pair directions')
    return sorted(pairs)


def run(spec_path,anchor,source,photos,out,exe):
    import pycolmap
    spec=read(spec_path)
    pairs=plan(spec)
    groups=spec['streams']
    scale=spec['scale']
    require(exe and source.is_file() and 0<scale<1e7 and not out.exists()
            and not any(out.resolve().is_relative_to(p.resolve()) for p in (anchor,photos))
            and shutil.disk_usage(out.parent).free-source.stat().st_size>55*2**30,
            'Check COLMAP, storage and fresh output outside the inputs')
    for ext in ('-wal','-journal'):
        f=Path(str(source)+ext)
        require(not f.exists() or not f.stat().st_size,'Use a closed, checkpointed database')
    old=pycolmap.Reconstruction(anchor)
    expected={old.images[k].name: k for k in old.reg_image_ids()}
    require(set(expected)==set(groups[spec['anchor']]),'Anchor membership mismatch')
    for views in groups.values():
        for n,r in views.items():
            path=(photos/n).resolve()
            require(path.is_relative_to(photos.resolve()) and sha(path)==r['sha'],'Check photo '+n)
    out.mkdir()
    db=out/'features.db'
    digest=sha(source)
    shutil.copyfile(source,db)
    require(digest==sha(db),'Database copy changed')
    conn=sqlite3.connect(db.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
    try:
        require(dict(conn.execute('SELECT name,image_id FROM images'))==expected,
                'Use the matching, anchor-only feature database')
    finally:
        conn.close()
    write(out/'streams.json',groups)
    for k,views in groups.items():
        if k==spec['anchor']:
            continue
        p=spec['params'][k]
        require(np.shape(p)==(12,) and np.isfinite(p).all(),'Expected FULL_OPENCV intrinsics')
        ls=out/('cam'+k+'.txt')
        with ls.open('x',encoding='utf-8') as f:
            f.writelines(n+'\n' for n in views)
        command(exe,out/('extract'+k+'.log'),50,'feature_extractor',database_path=db,
                image_path=photos,image_list_path=ls,**{'ImageReader.camera_model':'FULL_OPENCV',
                'ImageReader.camera_params':','.join(map(str,p)),'ImageReader.single_camera':1,
                'FeatureExtraction.num_threads':4,'SiftExtraction.max_num_features':6500})
        data=pycolmap.Database.open(db)
        try:
            ims={im.name:im for im in data.read_all_images()}
            require(all(np.allclose(data.read_camera(ims[n].camera_id).params,p,rtol=0,atol=1e-9)
                        for n in views),'Wrong camera intrinsics')
        finally:
            data.close()
    listing=out/'pairs.txt'
    with listing.open('x',encoding='utf-8') as f:
        f.writelines(f'{a} {b}\n' for a,b in pairs)
    command(exe,out/'match.log',50,'matches_importer',database_path=db,match_list_path=listing,
            match_type='pairs',**{'FeatureMatching.num_threads':4,'TwoViewGeometry.max_error':2.5})
    mapped=out/'mapped'
    mapped.mkdir()
    command(exe,out/'mapper.log',50,'mapper',database_path=db,image_path=photos,input_path=anchor,
            output_path=mapped,**{'Mapper.num_threads':5,'Mapper.ba_refine_focal_length':0,
            'Mapper.ba_refine_extra_params':0,'Mapper.ba_refine_principal_point':0,
            'Mapper.fix_existing_frames':1,'Mapper.multiple_models':0})
    validate(anchor,mapped,out/'streams.json',scale,out/'links')
    require(sha(source)==digest,'Anchor database changed during mapping')
    write(out/'receipt.json',dict(inputs=sha(spec_path),source=digest,pairs=sha(listing),
          check=sha(out/'links/check.json'),code=sha(Path(__file__)),database=sha(db)))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('spec','anchor','database','photos','out'):
        parser.add_argument(key,type=Path)
    parser.add_argument('--colmap',default='colmap')
    from .storage import parse_paths
    a=parse_paths(parser, raw="photos")
    run(a.spec.resolve(),a.anchor.resolve(),a.database.resolve(),a.photos.resolve(),a.out.resolve(),
        shutil.which(a.colmap))

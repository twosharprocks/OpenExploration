"""Local registration test on a copy of an existing multi-camera reconstruction."""
from pathlib import Path
import sqlite3
import shutil
import numpy as np
from .recovery_mesh import read,sha,write
from .refine_evidence import require
from .depth_bank import command

def pairs(views,window=10):
    """Use sequence proximity, never assumed 3D positions."""
    result=set()
    order=sorted(views,key=lambda n:(views[n]['time'],n))
    for i,a in enumerate(order):
        for b in order[i+1:]:
            dt=views[b]['time']-views[a]['time']
            if dt>window:break
            if views[a]['old'] and views[b]['old']:continue
            if views[a]['cam']==views[b]['cam'] or dt<=4:result.add((a,b))
    return sorted(result)

def run(plan,anchor,source,photos,out,exe,reserve=50):
    import pycolmap
    spec=read(plan)
    views=spec['views']
    rec=pycolmap.Reconstruction(anchor)
    expected={rec.images[k].name:k for k in rec.reg_image_ids()}
    require(set(expected)=={n for n,v in views.items() if v['old']},'Wrong anchor')
    require(not out.exists() and source.is_file() and not any(
        out.resolve().is_relative_to(v.resolve()) for v in (photos,anchor)) and
        shutil.disk_usage(out.parent).free>source.stat().st_size+(reserve+4)*2**30,'Check scratch space or inputs')
    for ext in ('-wal','-journal','-shm'):
        f=Path(str(source)+ext)
        require(not f.exists(),'Use a closed checkpointed source')
    for n,v in views.items():
        require(n and n==Path(n).name and not any(x.isspace() for x in n),'Invalid photo name')
        if not v['old']:
            require((photos/n).resolve().is_relative_to(photos.resolve()) and sha(photos/n)==v['sha'],'Wrong image')
    con=sqlite3.connect(source.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
    try:
        dbnames=dict(con.execute('SELECT name,image_id FROM images'))
        require(all(dbnames.get(n)==k for n,k in expected.items()) and
                not any(n in dbnames for n,v in views.items() if not v['old']),'Wrong anchor database')
    finally:con.close()
    out.mkdir()
    db=out/'features.db'
    digest=sha(source)
    shutil.copyfile(source,db)
    require(sha(db)==digest,'Copy failed')
    for k,params in spec['params'].items():
        group=[n for n,v in views.items() if not v['old'] and v['cam']==k]
        if not group:continue
        require(k.isalnum() and len(params)==12 and np.isfinite(params).all(),'Invalid camera')
        listing=out/('new'+k+'.txt')
        with listing.open('x',encoding='utf8') as f:f.writelines(n+'\n' for n in group)
        command(exe,out/('extract'+k+'.log'),reserve,'feature_extractor',database_path=db,image_path=photos,
            image_list_path=listing,**{'ImageReader.camera_model':'FULL_OPENCV','ImageReader.single_camera':1,
            'ImageReader.camera_params':','.join(map(str,params)),'FeatureExtraction.num_threads':4,
            'SiftExtraction.max_num_features':6500})
    listing=out/'pairs.txt'
    with listing.open('x',encoding='utf8') as f:f.writelines(f'{a} {b}\n' for a,b in pairs(views))
    command(exe,out/'match.log',reserve,'matches_importer',database_path=db,match_list_path=listing,
        match_type='pairs',**{'FeatureMatching.num_threads':4,'TwoViewGeometry.max_error':2.5})
    mapped=out/'mapped'
    mapped.mkdir()
    command(exe,out/'mapper.log',reserve,'mapper',database_path=db,image_path=photos,input_path=anchor,
        output_path=mapped,**{'Mapper.num_threads':5,'Mapper.ba_refine_focal_length':0,
        'Mapper.ba_refine_extra_params':0,'Mapper.ba_refine_principal_point':0,
        'Mapper.fix_existing_frames':1,'Mapper.multiple_models':0})
    model=pycolmap.Reconstruction(mapped)
    registered={model.images[k].name for k in model.reg_image_ids()}
    require(set(expected)<=registered,'Lost fixed views')
    for n,k in expected.items():
        a,b=rec.images[k],model.images[k]
        require(a.name==b.name and np.allclose(a.cam_from_world().matrix(),b.cam_from_world().matrix(),rtol=0,atol=1e-9)
                and np.array_equal(a.camera.params,b.camera.params),'Anchor moved')
    added=sorted(registered-set(dbnames))
    for n in added:
        require(n in views and np.allclose(model.find_image_with_name(n).camera.params,
            spec['params'][views[n]['cam']],atol=1e-9,rtol=0),'Unexpected camera')
    require(sha(source)==digest,'Source changed')
    write(out/'extension.json',dict(source=digest,plan=sha(plan),code=sha(Path(__file__)),pairs=sha(listing),
        fixed=len(expected),added=added,previously_unregistered=sorted((registered&set(dbnames))-set(expected)),
        model={v.name:sha(v) for v in mapped.glob('*.bin')}))

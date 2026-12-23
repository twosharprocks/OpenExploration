"""Start a local reconstruction from a distant seed with no pose inputs."""
import sqlite3
import shutil
from pathlib import Path
from .depth_bank import command
from .recovery_mesh import read,sha,write
from .refine_evidence import require

def run(plan,source,photos,out,exe,lo,hi,seed,reserve=50,angle=16):
    views=read(plan)['views']
    names=sorted(n for n,v in views.items() if lo<=v['time']<=hi)
    require(len(names)>=3 and len(seed)==2 and len(set(seed))==2 and set(seed)<=set(names),
            'Select two distinct seed views inside the window')
    require(all(n==Path(n).name and not any(c.isspace() for c in n) for n in names),'Invalid filename')
    require(source.is_file() and not out.exists() and
            shutil.disk_usage(out.parent).free>source.stat().st_size+(reserve+2)*2**30,'Check destination and storage')
    for ext in ('-wal','-journal'):
        f=Path(str(source)+ext)
        require(not f.exists() or not f.stat().st_size,'Wait for a checkpointed database')
    out.mkdir()
    db=out/'matches.db'
    digest=sha(source)
    shutil.copyfile(source,db)
    require(sha(db)==digest,'Copy changed')
    con=sqlite3.connect(db.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
    try:
        ids=dict(con.execute('SELECT name,image_id FROM images'))
        require(set(names)<=ids.keys(),'Missing images')
        a,b=sorted(ids[n] for n in seed)
        n=con.execute('SELECT rows FROM two_view_geometries WHERE pair_id=?',(a*2147483647+b,)).fetchone()
        require(n and n[0]>=100,'Seed pair has too few matches')
    finally:con.close()
    listing=out/'images.txt'
    with listing.open('x',encoding='utf8') as f:f.writelines(n+'\n' for n in names)
    mapped=out/'mapped'
    mapped.mkdir()
    require(6<=angle<=30,'Invalid initial angle')
    write(out/'setup.json',dict(plan=sha(plan),source=digest,seed=seed,window=[lo,hi],inliers=n[0],angle=angle,code=sha(Path(__file__))))
    command(exe,out/'mapper.log',reserve,'mapper',database_path=db,image_path=photos,output_path=mapped,
            **{'Mapper.num_threads':5,'Mapper.ba_refine_focal_length':0,'Mapper.ba_refine_extra_params':0,
               'Mapper.ba_refine_principal_point':0,'Mapper.multiple_models':0,'Mapper.image_list_path':listing,
               'Mapper.init_image_id1':a,'Mapper.init_image_id2':b,'Mapper.random_seed':7,
               'Mapper.init_min_tri_angle':angle,'Mapper.init_num_trials':3})
    require(sha(source)==digest,'Source changed')
    import pycolmap
    candidates=list(mapped.rglob('images.bin'))
    require(len(candidates)==1,'Expected one seeded model')
    model=pycolmap.Reconstruction(candidates[0].parent)
    found={model.images[k].name for k in model.reg_image_ids()}
    require(set(seed)<=found<=set(names),'Unexpected membership')
    write(out/'result.json',dict(registered=sorted(found),points=model.num_points3D(),
          model={p.name:sha(p) for p in candidates[0].parent.glob('*.bin')}))

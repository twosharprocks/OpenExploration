"""Re-estimate each camera trajectory without pose priors, then measure frame sensitivity."""
import argparse
import hashlib
import shutil
from pathlib import Path
import numpy as np

from .depth_bank import command
from .recovery_mesh import read, write, sha
from .refine_evidence import require


def similarity(source, target):
    """Least-squares proper similarity on matched camera centres, row-vector convention."""
    x = source-source.mean(0)
    y = target-target.mean(0)
    require(source.shape == target.shape and len(x)>=5 and np.linalg.matrix_rank(x)>=2,
            'Insufficient centre spread')
    u,s,vt = np.linalg.svd(x.T@y)
    sign = np.array([1.,1.,np.sign(np.linalg.det(u@vt))])
    rot = (u*sign)@vt
    scale = float(s@sign / (x*x).sum())
    return rot,scale,target.mean(0)-scale*source.mean(0)@rot


def verify_database(db, original):
    """Allow the mapper's single SQLite header counter update only."""
    for suffix in ('-wal','-journal'):
        extra = Path(str(db)+suffix)
        require(not extra.exists() or not extra.stat().st_size,'Uncheckpointed database')
    if sha(db)==original:
        return 'unchanged'
    with db.open('rb') as stream:
        header = bytearray(stream.read(100))
        counter = int.from_bytes(header[24:28],'big')
        require(header[:16]==b'SQLite format 3\x00' and header[24:28]==header[92:96]
                and counter>0,'Unexpected database change')
        # Compare in memory. Never write the old counter into a live file.
        header[24:28]=header[92:96]=(counter-1).to_bytes(4,'big')
        check=hashlib.sha256(header)
        for chunk in iter(lambda:stream.read(2**20),b''):
            check.update(chunk)
        require(check.hexdigest()==original,'Database payload changed')
    return 'header counters only'


def run(root, photos, side, exe, resume=False):
    import pycolmap
    folder = root/side
    base = read(folder/'fresh.json')
    sel = read(root/'selection.json')
    out = folder/'independent'
    require((resume or not out.exists()) and not (out/'check.json').exists()
            and not out.resolve().is_relative_to(photos.resolve()) and
            base['selection']==sha(root/'selection.json')
            and all(sha(folder/'native'/n)==h for n,h in base['native'].items()), 'Check fresh camera bank')
    require(shutil.disk_usage(folder).free/2**30>53,'Check local disk reserve')
    if not resume:
        require(base['db']==sha(folder/'features.db'),'Unexpected database')
        out.mkdir()
        command(exe,out/'mapper.log',52,'mapper',database_path=folder/'features.db',image_path=photos,
                output_path=out,**{'Mapper.num_threads':5,'Mapper.ba_refine_focal_length':0,
                'Mapper.ba_refine_extra_params':0,'Mapper.ba_refine_principal_point':0,
                'Mapper.init_min_tri_angle':6,'Mapper.min_model_size':8})
    log=read(out/'mapper.json')
    require(log['exit']==0 and str(folder/'features.db') in log['command']
            and str(out) in log['command'],'Mapper did not finish')
    state=verify_database(folder/'features.db',base['db'])
    common = pycolmap.Reconstruction(folder/'native')
    frame = sel['frame']
    chunks = []
    for path in sorted(out.glob('*/images.bin')):
        model = pycolmap.Reconstruction(path.parent)
        names = sorted(model.images[i].name for i in model.reg_image_ids())
        require(set(names)<=set(sel['names'][side]),'Wrong camera in mapping')
        if len(names)<8:
            continue
        def centres(rec):
            return np.array([rec.find_image_with_name(n).projection_center() for n in names])
        x = centres(model)
        y = centres(common) @ frame['rotation'] * frame['scale'] + frame['offset']
        # Alternate control and check centres only after the independent map has been built.
        fit = np.arange(len(x))%2==0
        if fit.sum()<5:
            continue
        rot,scale,t = similarity(x[fit],y[fit])
        z = x @ rot * scale + t
        dist = np.linalg.norm(z-y,axis=1)
        stats = np.percentile(dist[~fit],[50,90,100]).tolist()
        xyz = np.array([p.xyz for p in model.points3D.values()]) @ rot * scale + t
        filename = path.parent.name+'-metric.npz'
        np.savez_compressed(out/filename,xyz=xyz,names=names,check=~fit,original=y,reestimated=z)
        chunks.append(dict(model=path.parent.name,images=len(names),points=len(xyz),
                     check_count=int(sum(~fit)),check_m=stats,scale=scale,rotation=rot.tolist(),
                     offset=t.tolist(),file=filename,sha=sha(out/filename)))
    write(out/'check.json',dict(fresh=sha(folder/'fresh.json'),code=sha(Path(__file__)),chunks=chunks,
          db=sha(folder/'features.db'),change=state))
    print(side,[(r['images'],r['points'],r['check_m']) for r in chunks])


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('root',type=Path)
    p.add_argument('photos',type=Path)
    p.add_argument('side',choices=['A','B'])
    p.add_argument('--colmap',default='colmap')
    p.add_argument('--resume',action='store_true')
    from .storage import parse_paths
    args=parse_paths(p, raw="photos", writes="root")
    run(args.root.resolve(),args.photos.resolve(),args.side,shutil.which(args.colmap),args.resume)

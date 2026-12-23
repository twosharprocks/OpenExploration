"""Run a registered underwater component through shared stereo, checked fusion and meshing."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import subprocess
import json
import math
import shutil
from .__main__ import sha,write
from .sections import plan,fuse,load_plan
from .section_check import check
from .whole import combine,surface


def main():
    p=ArgumentParser(description=__doc__)
    for k in ['work','transform']:
        p.add_argument(k,type=Path)
    p.add_argument('--prepare',nargs=2,metavar=('MODEL','PHOTOS'),
                   help='Start a fresh run from a registered model and local photos')
    p.add_argument('--jobs',type=int,choices=[1,2,3],default=1)
    p.add_argument('--colmap',default='colmap')
    p.add_argument('--reserve-gib',type=float,required=True)
    p.add_argument('--edge',type=int,default=960)
    p.add_argument('--size',type=int,default=100)
    p.add_argument('--extra',type=int,default=25)
    p.add_argument('--run',action='store_true')
    from .storage import child_flags, parse_paths
    a, storage=parse_paths(p, raw="transform", writes="work", with_layout=True)
    root=a.work.resolve()
    t=json.loads(a.transform.read_bytes())
    tr={k:t[k] for k in ['scale','rotation','offset']}
    exe=shutil.which(a.colmap)
    if not exe or not 0<=a.reserve_gib<=100000 or not 0<tr['scale']<1e7:
        p.error('Check COLMAP, reserve and calibration')
    bank,layout,report,tiles,merged,model=[root/k for k in ['bank','plan','check.json','tiles','merged','model']]
    if a.prepare:
        if root.exists() or any(root.is_relative_to(Path(q).resolve()) for q in a.prepare):
            p.error('Use a fresh workspace outside inputs')
        cmd=[sys.executable,'-B','-m','caveflow.depth_bank',*a.prepare,str(bank),'--colmap',exe,
             '--reserve-gib',str(a.reserve_gib+10),'--edge',str(a.edge)]
        subprocess.run(cmd+child_flags(storage)+(['--run'] if a.run else []),check=True)
    elif not (bank/'bank.json').exists():
        p.error('Need a completed bank/ or --prepare')
    if not a.run:
        print('Dry run. Allow extra room for fused clouds and Poisson reconstruction.')
        return
    if not layout.exists():
        plan(bank/'sparse',layout,a.size,a.extra,8)
    groups=load_plan(layout,bank)
    if not report.exists():
        check(bank,layout,tr['scale'],report)
    info=json.loads(report.read_bytes())
    if (not info['connected'] or info['plan']!=sha(layout/'sections.json')
            or not math.isclose(info['scale'],tr['scale'],rel_tol=1e-12)):
        raise ValueError('Check scale and section connectivity before fusion')
    bh=sha(bank/'bank.json')
    todo=[]
    for g in groups:
        folder=tiles/g['id']
        if folder.exists() and any(p.is_file() for p in folder.rglob('*')):
            m=json.loads((folder/'run.json').read_bytes())
            if m['core_only'] or m['plan']!=info['plan'] or m['bank']!=bh or m['cloud']!=sha(folder/'fused.ply'):
                raise ValueError('Cannot reuse '+str(folder))
        else:
            todo.append(g['id'])
    print('Pending sections:',todo,flush=True)
    def batch(names):
        if names:
            fuse(bank,layout,tiles,exe,a.reserve_gib+5,names)
    with ThreadPoolExecutor(a.jobs) as pool:
        list(pool.map(batch,[todo[i::a.jobs] for i in range(a.jobs)]))
    if not merged.exists():
        combine(bank,layout,report,tiles,tr,merged,.035)
    receipt=json.loads((merged/'merge.json').read_bytes())
    if (receipt['transform']!=tr or receipt['overlap']!=sha(merged/'overlap.json') or
            json.loads((merged/'overlap.json').read_bytes())['checks']!=sha(report)):
        raise ValueError('Stale merge')
    if not model.exists():
        surface(merged,model,exe,a.reserve_gib,10,7,.06,.15,4)
    done=json.loads((model/'surface.json').read_bytes())
    if done['source']!=sha(merged/'merge.json') or any(sha(model/k)!=v for k,v in done['outputs'].items()):
        raise ValueError('Check surface receipt')
    print('Verified',done['faces'],'faces at',model/'surface.glb',flush=True)


if __name__=='__main__':
    main()

"""Build and lock two training meshes before a stream-level evaluation."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

from .blind_surface import lock, verify as verify_mesh
from .recovery_mesh import read, write, sha
from .refine_evidence import require
from .split_stereo import finish


def signature(folder):
    r = read(folder/'surface.json')
    require(all(sha(folder/n)==h for n,h in r['outputs'].items()),'Changed model')
    return sha(folder/'surface.json')


def verify(root):
    info = read(root/'frozen.json')
    require(info['selection']==sha(root/'selection.json') and
            info['training']==sha(root/'A/fresh.json'),'Selection changed')
    for label, folder in [('base',root),('fine',root/'fine')]:
        require(info[label]==sha(folder/'locked/lock.json')
                and verify_mesh(folder,folder/'locked')['prospective'], 'Training lock changed')
    return info


def run(trial, photos, root, stage, exe, fine_edge, baseline=None, candidate=None, flags=()):
    registry=read(trial/'bank/inputs.json')
    sel=read(root/'selection.json')
    side='B' if stage=='test' else 'A'
    source=root/side
    fresh=read(source/'fresh.json')
    require(exe and fresh['selection']==sha(root/'selection.json') and
            sel['bank']==sha(trial/'bank/bank.json') and
            sha(trial/'bank/inputs.json')==read(trial/'bank/bank.json')['inputs']
            and all(sha(source/'native'/f)==h for f,h in fresh['native'].items())
            and not any(root.resolve().is_relative_to(p.resolve()) for p in (trial,photos)),
            'Changed training inputs or unsafe output')
    if side=='A':
        require(not (root/'B').exists() and not (root/'frozen.json').exists(),'Training closed')
    else:
        verify(root)
        require(read(root/'release.json')==dict(lock=sha(root/'frozen.json'),
                selection=sha(root/'selection.json')),'No matching validation release')
    folder=root
    edge=sel['edge']
    if stage=='fine':
        require(sel['edge']<fine_edge<=2400 and verify_mesh(root,root/'locked')['prospective'],
                'Lock the first surface and choose a larger edge')
        edge=fine_edge
        folder=root/'fine'
        folder.mkdir(exist_ok=True)
        require(not (folder/'selection.json').exists(),'Fine split already staged')
        write(folder/'selection.json',dict(sel,edge=edge))
    dest=folder/side
    high=dest/'high'
    require(not (dest/'result.json').exists(),'Already fused')
    if not high.exists():
        subprocess.run([sys.executable,'-B','-m','caveflow.depth_bank',str(source/'native'),str(photos),
                  str(high),'--edge',str(edge),'--colmap',exe,'--reserve-gib','53','--run',*flags],check=True)
    inputs=read(high/'inputs.json')
    bank=read(high/'bank.json')
    require(inputs['model']==fresh['native'] and inputs['edge']==edge and not bank['missing']
            and sha(high/'inputs.json')==bank['inputs'] and set(bank['maps'])==set(sel['names'][side]),
            'Missing maps or incorrect stream')
    for n,hs in bank['maps'].items():
        require(all(sha(high/'stereo'/k/(n+'.photometric.bin'))==h for k,h in
                    zip(['depth_maps','normal_maps'],hs,strict=True)),'Map data changed')
    finish(dest,sel['names'][side],registry,exe,50)
    if side=='B':
        return
    lock(trial,folder,folder/'locked',sorted(sel['groups']),exe,50)
    if stage=='fine':
        require(not (root/'B').exists(),'Validation started before lock')
        require((baseline is None)==(candidate is None),'Provide both comparison surfaces')
        write(root/'frozen.json',dict(selection=sha(root/'selection.json'),training=sha(root/'A/fresh.json'),
            base=sha(root/'locked/lock.json'),fine=sha(folder/'locked/lock.json'),
            prior=[signature(d) for d in (baseline,candidate)] if baseline else [],
            tolerance_m=.10,threshold_pct=5.,voxel_m=.02,code=sha(Path(__file__))))
        verify(root)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('stage',choices=['base','fine','test'])
    for name in ('trial','photos','root'):
        p.add_argument(name,type=Path)
    p.add_argument('--fine-edge',type=int,default=1392)
    p.add_argument('--colmap',default='colmap')
    p.add_argument('--baseline',type=Path)
    p.add_argument('--candidate',type=Path)
    from .storage import child_flags, parse_paths
    a, storage=parse_paths(p, raw="photos", writes="root", with_layout=True)
    run(a.trial.resolve(),a.photos.resolve(),a.root.resolve(),a.stage,shutil.which(a.colmap),
        a.fine_edge,a.baseline,a.candidate,child_flags(storage))

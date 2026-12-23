"""Build the shared COLMAP depth workspace once per registered image."""
import argparse
import shutil
from pathlib import Path
import subprocess
import json
import time
from .__main__ import sha, write
from .selection import views


def command(exe, log, reserve, op, *, env=None, **options):
    args = [exe, op, '--log_target', 'stderr']
    for k, v in options.items():
        args.extend(['--'+k, str(v)])
    if shutil.disk_usage(log.parent).free < reserve*2**30:
        raise ValueError('Disk reserve breached')
    start = time.monotonic()
    with log.open('xb') as stream:
        result = subprocess.run(args, stdout=stream, stderr=subprocess.STDOUT, env=env)
    elapsed = round(time.monotonic()-start, 2)
    write(log.with_suffix('.json'), dict(command=args, seconds=elapsed, exit=result.returncode))
    print(op, elapsed, flush=True)
    result.check_returncode()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for k in ('model', 'images', 'out'):
        p.add_argument(k, type=Path)
    p.add_argument('--colmap', default='colmap')
    p.add_argument('--edge', type=int, default=960)
    p.add_argument('--reserve-gib', type=float, required=True)
    p.add_argument('--run', action='store_true')
    from .storage import parse_paths
    a, storage = parse_paths(p, raw="images", with_layout=True)
    model, images, out = [k.resolve() for k in (a.model,a.images,a.out)]
    exe = shutil.which(a.colmap)
    if not exe or out.exists() or any(out.is_relative_to(q) for q in [model, images]):
        p.error('Provide COLMAP and a new workspace outside both sources')
    if not 320 <= a.edge <= 4096 or not 0 <= a.reserve_gib < 100000:
        p.error('Invalid resolution or reserve')
    registered = views(model)
    n = len(registered)
    estimate = 2 + n*a.edge**2*36/2**30
    print(f'{n} photos. Allow {estimate:.2f} GiB for depth processing', flush=True)
    if n < 5 or shutil.disk_usage(next(q for q in out.parents if q.exists())).free < (estimate+a.reserve_gib)*2**30:
        p.error('Too few cameras or insufficient storage')
    for k in registered:
        if not (images/k).resolve().is_relative_to(images) or not (images/k).is_file():
            p.error('Missing or external input '+k)
    if not a.run:
        return
    fingerprints = {v.name:sha(v) for v in model.glob('*.bin')}
    photos = {k:sha(images/k) for k in registered}
    env = storage.scratch_env(out.relative_to(storage.working)) if storage else None
    out.mkdir(parents=True)
    version = subprocess.check_output([exe,'help'], stderr=subprocess.STDOUT, env=env).decode(errors='replace').splitlines()[0]
    write(out/'inputs.json', dict(photos=photos,model=fingerprints,edge=a.edge,version=version,code=sha(Path(__file__))))
    command(exe, out/'undistort.log', a.reserve_gib, 'image_undistorter', env=env,
            image_path=images,input_path=model,output_path=out,max_image_size=a.edge,
            num_threads=6,num_patch_match_src_images=7)
    data=views(out/'sparse')
    if set(data)!=set(registered) or any(data[k][0]!=registered[k][0] for k in data):
        raise ValueError('Pose or membership changed')
    del data
    command(exe, out/'stereo.log',a.reserve_gib,'patch_match_stereo',env=env,workspace_path=out,**{
        'PatchMatchStereo.gpu_index':0,'PatchMatchStereo.window_radius':4,
        'PatchMatchStereo.window_step':2,'PatchMatchStereo.num_samples':8,
        'PatchMatchStereo.num_iterations':3,'PatchMatchStereo.cache_size':6,
        'PatchMatchStereo.geom_consistency':0})
    if fingerprints!={v.name:sha(v) for v in model.glob('*.bin')} or any(sha(images/k)!=v for k,v in photos.items()):
        raise ValueError('Inputs changed')
    maps={}
    for name in registered:
        files=[out/'stereo'/folder/(name+'.photometric.bin') for folder in ['depth_maps','normal_maps']]
        if all(q.is_file() and q.stat().st_size>32 for q in files):
            maps[name]=[sha(q) for q in files]
    missing=sorted(set(registered)-maps.keys())
    write(out/'bank.json',dict(inputs=sha(out/'inputs.json'),maps=maps,missing=missing,
          sparse={v.name:sha(v) for v in (out/'sparse').glob('*.bin')}))
    print(len(maps),'complete depth/normal pairs.',len(missing),'missing.')
    if missing:
        raise SystemExit(2)


if __name__=='__main__':
    main()

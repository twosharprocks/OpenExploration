"""Section stereo with geometry locked before processing validation images."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
from .refine_evidence import require
from .recovery_mesh import sha, read, write
from .sections import load_plan
from .selection import views
from .split_stereo import finish, folds, validate_groups
from .recovery import subset


def partition(plan, requested, cameras, photos, exclude):
    require(len(requested)==len(set(requested)) and all(s.isalnum() for s in requested),
            'Use unique section identifiers')
    wanted={g['id']:set(g['core']+g['overlap']) for g in plan if g['id'] in requested}
    require(wanted and set(wanted)==set(requested),'Unknown or empty selection')
    banned={photos[name] for name in exclude}
    by_camera={}
    for n in sorted(set.union(*wanted.values())):
        if photos[n] not in banned:
            by_camera.setdefault(cameras[n],[]).append(n)
    side=folds(by_camera)
    groups={k:{s:sorted(n for n in names if side.get(n)==s) for s in 'AB'} for k,names in wanted.items()}
    require(all(len(row[s])>=5 for row in groups.values() for s in 'AB'),'Too few views in a section')
    return groups,validate_groups(groups,photos)


def source(trial):
    bank=trial/'bank'
    meta=read(bank/'bank.json')
    require(sha(bank/'inputs.json')==meta['inputs'],'Changed image registry')
    return read(bank/'inputs.json')


def prepare(args, flags=()):
    trial,out=args.trial.resolve(),args.out.resolve()
    bank=trial/'bank'
    registry=source(trial)
    plan=load_plan(trial/'plan',bank)
    cameras={k:v[2] for k,v in views(bank/'sparse',with_camera=True).items()}
    exclude=set()
    for path in args.exclude:
        prior=read(path)
        require(prior['bank']==sha(bank/'bank.json'),'Wrong excluded bank')
        exclude.update(prior['names']['A']+prior['names']['B'])
    groups,names=partition(plan,args.sections,cameras,registry['photos'],exclude)
    estimate=6+sum(map(len,names.values()))*args.edge**2*40/2**30
    require(not out.exists() and not out.is_relative_to(trial),'Use a fresh, separate workspace')
    require(320<=args.edge<=4096 and args.reserve_gib>=0 and
            shutil.disk_usage(next(p for p in out.parents if p.exists())).free/2**30>=args.reserve_gib+estimate,
            'Check edge and available storage')
    print({k:len(v) for k,v in names.items()},round(estimate,2),'GiB estimated',flush=True)
    out.mkdir(parents=True)
    write(out/'selection.json',dict(bank=sha(bank/'bank.json'),plan=sha(trial/'plan/sections.json'),
          frame=read(trial/'merged/merge.json')['transform'],names=names,groups=groups,
          excluded=[sha(p) for p in args.exclude],edge=args.edge,scratch_gib=estimate,
          code=sha(Path(__file__))))
    run_side(args,'A',flags)


def run_side(args,key,flags=()):
    out=args.out.resolve()
    trial=args.trial.resolve()
    native,photos=args.registered.resolve(),args.photos.resolve()
    exe=shutil.which(args.colmap)
    require(exe and not any(out.is_relative_to(p) for p in (native,photos,trial)),'Check executable and paths')
    info=read(out/'selection.json')
    inputs=source(trial)
    require(info['bank']==sha(trial/'bank/bank.json') and info['plan']==sha(trial/'plan/sections.json')
            and all(sha(native/name)==h for name,h in inputs['model'].items()) and
            validate_groups(info['groups'],inputs['photos'])==info['names'],'Changed source or split')
    dest=out/key
    require(not dest.exists() and args.reserve_gib>=0,'Use new split or check reserve')
    if key=='B':
        from .blind_surface import verify
        record=verify(out,out/'locked')
        require(record['prospective'],'B has already been processed')
        write(out/'release_B.json',dict(lock=sha(out/'locked/lock.json'),selection=sha(out/'selection.json')))
    chosen=info['names'][key]
    for name in chosen:
        image=photos/name
        require(image.resolve().is_relative_to(photos) and sha(image)==inputs['photos'][name],
                'Changed photo '+name)
    subset(native,dest/'native',chosen,1.)
    subprocess.run([sys.executable,'-B','-m','caveflow.depth_bank',str(dest/'native'),str(photos),
        str(dest/'high'),'--edge',str(info['edge']),'--colmap',exe,'--reserve-gib',str(args.reserve_gib+3),
        '--run',*flags],check=True)
    finish(dest,chosen,inputs,exe,args.reserve_gib)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('side',choices=['A','B'])
    for key in ('trial','registered','photos','out'):
        p.add_argument(key,type=Path)
    p.add_argument('--sections',nargs='+',default=[])
    p.add_argument('--exclude',type=Path,action='append',default=[])
    p.add_argument('--edge',type=int,default=960)
    p.add_argument('--colmap',default='colmap')
    p.add_argument('--reserve-gib',type=float,default=50.)
    from .storage import child_flags, parse_paths
    args, storage=parse_paths(p, raw="photos", with_layout=True)
    if args.side=='A':
        prepare(args,child_flags(storage))
    else:
        require(not args.sections and not args.exclude,'B must use the frozen selection')
        run_side(args,'B',child_flags(storage))


if __name__=='__main__':
    main()

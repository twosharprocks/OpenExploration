"""Iterate attached surface recovery across a measured cave in a fixed frame."""
import argparse
from pathlib import Path
import shutil
import subprocess
import numpy as np
from .coverage_stop import DEFAULT_MIN_IMPROVEMENT_PCT, threshold, decision
from .refine_evidence import prepare, load_inputs, require
from .recovery_mesh import owner, cluster_filter, read, get_mesh, review, sha, write
from .recovery_rim import shared_edges
from .surface_guard import save_mesh
from .model import glb

WORKER=Path(__file__).resolve().parent/'blender_tools/refine_measure.py'
if not WORKER.is_file():
    WORKER=Path(__file__).resolve().parents[1]/'tools/refine_measure.py'


def expand(source, current, mapping, ids):
    x,rgb,tri=source
    v,c,f=current
    used=np.unique(tri[ids])
    more=used[mapping[used]<0]
    updated=mapping.copy()
    updated[more]=len(v)+np.arange(len(more))
    added=updated[tri[ids]]
    return (np.vstack((v,x[more])),np.vstack((c,rgb[more])),np.vstack((f,added))),updated


def edge_check(f, more):
    # Restrict incidence counts to edges on proposed triangles.
    stride=int(max(f.max(),more.max()))+1
    def keys(t):
        e=np.sort(t[:,[[0,1],[1,2],[2,0]]],axis=2).astype(np.int64)
        return (e[:,:,0]*stride+e[:,:,1]).ravel()
    new=keys(more)
    unique,counts=np.unique(new,return_counts=True)
    old=keys(f)
    ix=np.searchsorted(unique,old)
    ix=ix[unique[np.minimum(ix,len(unique)-1)]==old]
    incidence=np.bincount(ix,minlength=len(unique))
    require((counts+incidence<=2).all() and len(ix)>0,'Nonmanifold or detached additions')
    return len(ix)


def assemble(source,current,mapping,taken,evidence,active):
    x,rgb,tri=source
    z=evidence
    eligible=z['ok']&~taken[z['ids']]&np.isin(z['labels'],active)
    ii=np.flatnonzero(eligible)
    rim=shared_edges(tri[z['ids'][ii]],tri[taken],len(x))
    groups={}
    for k in active:
        loc=z['labels'][ii]==k
        idx=ii[loc]
        ok=cluster_filter(tri[z['ids'][idx]],z['area'][idx],rim[loc])
        if ok.any():
            groups[k]=z['ids'][idx[ok]]
    return groups


def measure(root,model,points,args,patches=None):
    root.mkdir(parents=True)
    spec=dict(model=str(model.resolve()),model_sha256=sha(model),reference=str(args.reference.resolve()),
              reference_sha256=args.reference_sha256,object=args.object,worker=sha(WORKER))
    np.save(root/'samples.npy',points)
    if patches:
        source,current,mapping,groups=patches
        ids=np.concatenate(list(groups.values()))
        (x,_,f),_=expand(source,current,mapping,ids)
        tri=f[len(current[2]):]
        spec['shared_edges']=edge_check(current[2],tri)
        np.savez(root/'proposals.npz',tri=tri,new=x[len(current[0]):],original=len(current[0]))
        spec['patches']={k:len(idx) for k,idx in groups.items()}
        for k,idx in groups.items():
            save_mesh(root/(k+'.ply'),source[0],source[1],source[2][idx])
    else:
        spec['glb']=str((model.parent/'surface.glb').resolve())
    write(root/'request.json',spec)
    cmd=[args.blender,'--background','--factory-startup','--disable-autoexec','--python-exit-code','1',
         '--python',str(WORKER),'--',str(root.resolve())]
    with (root/'blender.log').open('xb') as stream:
        subprocess.run(cmd,stdout=stream,stderr=subprocess.STDOUT,check=True)
    return read(root/'measured.json')


def assess(root, groups, active, labels, test, limit):
    data=np.load(root/'check.npz')
    before=data['reverse']
    require(before.shape==labels.shape==test.shape and len(data['bad'])==sum(map(len,groups.values())),
            'Unexpected measurements')
    offset=0
    accepted=[]
    outcomes={}
    checks={}
    new=before.copy()
    for k in active:
        mask=labels==k
        if k not in groups:
            outcomes[k]=dict(continue_refinement=False,reason='no_attached_patch',min_improvement_pct=limit)
            continue
        n=len(groups[k])
        path=root/(k+'.npz')
        bad=int(data['bad'][offset:offset+n].sum())
        offset+=n
        with np.load(path) as z:
            require(len(z['forward'])==20000 and z['reverse'].shape==before.shape and
                    np.isfinite(z['reverse']).all() and (z['reverse']>=0).all(),'Invalid patch measurements')
            if not (mask&test).any():
                checks[k]=dict(passed=False,reason='no_holdout')
                outcomes[k]=dict(continue_refinement=False,reason='no_holdout',min_improvement_pct=limit)
                continue
            row=review(z['forward'],before[mask],z['reverse'][mask],test[mask],bad)
            row.update(faces=n,validation=sha(path),mesh=sha(root/(k+'.ply')))
            checks[k]=row
            if row['passed']:
                accepted.append(k)
                np.minimum(new,z['reverse'],out=new)
            # Never credit a section with a neighbouring patch's gain.
            outcomes[k]=decision(before[mask],np.minimum(before[mask],z['reverse'][mask]),row['passed'],limit)
    write(root/'review.json',dict(groups=checks,accepted=accepted,sections=outcomes,measured=sha(root/'check.npz')))
    return accepted,outcomes,before,new


def state_summary(labels,test,a,b,decisions,added,carried):
    result={}
    for name,record in decisions.items():
        mask=labels==name
        first=a<=.10
        last=b<=.10
        result[name]=dict(samples=int(mask.sum()),before=int((mask&first).sum()),
            after=int((mask&last).sum()),held_gain=int((mask&test&last&~first).sum()),
            previously_stopped=name in carried,reason=record['reason'],
            **added.get(name,dict(faces=0,area_m2=0.)))
    return result


def refine(args):
    trial,base,out=args.trial.resolve(),args.base.resolve(),args.out.resolve()
    limit=threshold(args.min_improvement_pct)
    sources=[trial,base]+([args.extra.resolve()] if args.extra else [])
    require(not out.exists() and all(not out.is_relative_to(q) for q in sources), 'Use a fresh working directory')
    require(shutil.which(args.blender) and args.reserve_gib>=0,'Check Blender and disk reserve')
    def space():
        free=shutil.disk_usage(next(p for p in out.parents if p.exists())).free/2**30
        require(free>=args.reserve_gib+args.scratch_gib and args.scratch_gib>=2,'Check scratch and reserve')
        return round(free,2)
    free=space()
    require(sha(args.reference)==args.reference_sha256,'Reference checksum mismatch')
    pts=np.load(args.samples,allow_pickle=False)
    require(pts.ndim==2 and pts.shape[1]==3 and len(pts) and np.isfinite(pts).all(),'Expected fixed XYZ samples')
    if (base/'reopened.json').exists():
        require(read(base/'reopened.json')['reference']==args.reference_sha256,'Different prior reference')
    if (base/'decision.json').exists():
        previous=read(base/'decision.json')
        require(previous.get('samples_sha256',sha(args.samples))==sha(args.samples) and
                previous.get('reference_sha256',args.reference_sha256)==args.reference_sha256,'Changed comparison')
        require(previous.get('requested_object',args.object)==args.object,'Reference object selection changed')
    info=prepare(trial,base,out,args.extra)
    active=info['active']
    carried=set(info['groups'])-set(active)
    decisions=info['previous'].copy()
    if not active:
        print('All sections previously stopped. No new model written.')
        return
    labels=owner(trial)(pts)
    test=(np.floor(pts/.5).astype(np.int64)@np.array([13,7,3])%2)==0
    np.savez(out/'split.npz',group=labels,test=test,near=labels!='')
    source,current,(mapping,taken,moved)=load_inputs(trial,base)
    original=current
    require(sha(out/'evidence.npz')==info['evidence'],'Changed evidence')
    evidence=dict(np.load(out/'evidence.npz'))
    areas=np.zeros(len(taken))
    areas[evidence['ids']]=evidence['area']
    added={}
    history=[]
    model=base/'supported.ply'
    start=expected=None
    while active:
        space()
        groups=assemble(source,current,mapping,taken,evidence,active)
        if not groups:
            for name in active:
                decisions[name]=dict(continue_refinement=False,reason='no_attached_patch',min_improvement_pct=limit)
            break
        root=out/('pass%02d'%(len(history)+1))
        print(root.name,{k:len(v) for k,v in groups.items()},flush=True)
        measured=measure(root,model,pts,args,(source,current,mapping,groups))
        accepted,outcomes,baseline,new=assess(root,groups,active,labels,test,limit)
        if start is None:
            start=baseline
            if (base/'check.npz').exists():
                require(np.allclose(start,np.load(base/'check.npz')['reverse'],rtol=0,atol=2e-5),
                        'Baseline distances differ from prior model')
        else:
            require(np.array_equal(baseline<=.10,expected<=.10),'Pass did not reproduce predicted coverage')
        decisions.update(outcomes)
        history.append(dict(stage=root.name,review=sha(root/'review.json'),accepted=accepted,
                            reference=measured['reference_object']))
        print('Validated',accepted,flush=True)
        if not accepted:
            break
        ids=np.concatenate([groups[k] for k in accepted])
        require(not taken[ids].any() and len(ids)==len(np.unique(ids)), 'Repeated recovery')
        for name in accepted:
            bucket=added.setdefault(name,dict(faces=0,area_m2=0.))
            bucket['faces']+=len(groups[name])
            bucket['area_m2']+=float(areas[groups[name]].sum())
        current,mapping=expand(source,current,mapping,ids)
        edge_check(current[2][:-len(ids)],current[2][-len(ids):])
        taken[ids]=True
        expected=new
        active=[k for k in accepted if outcomes[k]['continue_refinement']]
        if active:
            model=root/'next.ply'
            save_mesh(model,*current)
    record=dict(bank=info['bank'],sections=decisions,passes=history,initial_free_gib=free,
                min_improvement_pct=limit,reference_sha256=args.reference_sha256,
                samples_sha256=sha(args.samples),requested_object=args.object,
                parent=info['parent'],code=sha(Path(__file__)),
                evidence=sha(out/'evidence.json'))
    if not added:
        write(out/'decision.json',record)
        print('No validated additions. Keep the previous working model.')
        return
    space()
    dest=out/'working'
    dest.mkdir()
    save_mesh(dest/'supported.ply',*current)
    final=get_mesh(dest/'supported.ply')
    require(all(np.array_equal(old,new[:len(old)]) for old,new in zip(original,final)) and
            all(np.array_equal(a,b) for a,b in zip(current,final)),'Changed topology, vertices or colours')
    edge_count=edge_check(original[2],final[2][len(original[2]):])
    glb(dest/'surface.glb',*final,4)
    reopened=measure(dest/'verify',dest/'supported.ply',pts,args)
    actual=np.load(dest/'verify/check.npz')['reverse']
    require(np.array_equal(actual<=.1,expected<=.1) and np.all(actual<=start+2e-5)
            and reopened['glb_faces']==len(final[2]),'Final model failed verification')
    require(sha(base/'supported.ply')==info['parent'] and sha(trial/'bank/bank.json')==info['bank'],
            'Inputs changed during refinement')
    record['summary']=state_summary(labels,test,start,actual,decisions,added,carried)
    record['shared_edges']=edge_count
    record['final_free_gib']=space()
    area=sum(v['area_m2'] for v in added.values())
    write(dest/'surface.json',dict(frame=info['frame'],baseline=info['parent'],added=added,
          area_m2=read(base/'surface.json')['area_m2']+area,vertices=len(final[0]),faces=len(final[2]),
          outputs={p:sha(dest/p) for p in ('supported.ply','surface.glb')}))
    write(dest/'decision.json',record)
    print(len(final[2])-len(original[2]),'added triangles,',round(area,3),'square metres. Verified',dest)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('trial','base','samples','reference','out'):
        p.add_argument(name,type=Path)
    p.add_argument('--reference-sha256',required=True)
    p.add_argument('--extra',type=Path)
    p.add_argument('--object')
    p.add_argument('--blender',default='blender')
    p.add_argument('--reserve-gib',type=float,default=50.)
    p.add_argument('--scratch-gib',type=float,default=4.)
    p.add_argument('--min-improvement-pct',type=threshold,default=DEFAULT_MIN_IMPROVEMENT_PCT)
    from .storage import parse_paths
    refine(parse_paths(p, raw="reference"))


if __name__=='__main__':
    main()

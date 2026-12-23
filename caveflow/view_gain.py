"""Measure complementary photographic coverage on one frozen set of reference points."""
import argparse
from pathlib import Path
import numpy as np

from .coverage_stop import decision
from .recovery_mesh import read, sha, write
from .refine_evidence import require


def overlap(first, second, limit=5.):
    """Estimate potential coverage with both views, without joining geometry."""
    first, second = np.asarray(first), np.asarray(second)
    require(first.shape == second.shape, 'Unpaired samples')
    for x in (first,second):
        require(np.isfinite(x).all() and (x>=0).all(), 'Invalid distances')
    row = decision(first,np.minimum(first,second),True,limit)
    # This is a diagnostic, never a geometric acceptance decision.
    return dict(samples=row['samples'],primary=row['covered_before'],
                alternate=int((second<=.10).sum()),both=int(((first<=.10)&(second<=.10)).sum()),
                union=row['covered_after'],additional=row['gained'],
                improvement_pct=row['improvement_pct'],
                meets_threshold=(row['improvement_pct'] is not None and
                                 row['improvement_pct']>=limit and row['gained']>0))


def evidence(folder):
    request=read(folder/'request.json')
    report=read(folder/'measured.json')
    require('glb' in request and report['model_faces']==report['glb_faces']
            and request['model_sha256']==sha(Path(request['model']))
            and request['reference_sha256']==sha(Path(request['reference'])),
            'Expected a verified mesh comparison')
    samples=folder/'samples.npy'
    with np.load(folder/'check.npz',allow_pickle=False) as data:
        d=data['reverse']
    require(np.load(samples,allow_pickle=False,mmap_mode='r').shape==(len(d),3),
            'Missing reference distances')
    return d,dict(reference=request['reference_sha256'],object=request['object'],
                  samples=sha(samples),worker=request['worker']),dict(
                  model=request['model_sha256'],check=sha(folder/'check.npz'),
                  request=sha(folder/'request.json'),measured=sha(folder/'measured.json'))


def compare(primary,alternate,refinement,out,limit=5.):
    a,base,first=evidence(primary)
    b,test,second=evidence(alternate)
    require(base==test and first['model']!=second['model'],'Check reference, samples and mesh identities')
    with np.load(refinement/'split.npz',allow_pickle=False) as z:
        labels,held=z['group'],z['test']
    points=np.load(primary/'samples.npy',allow_pickle=False)
    expected=(np.floor(points/.5).astype(np.int64)@np.array([13,7,3])%2)==0
    source=refinement/'pass01'
    require(labels.shape==a.shape and np.array_equal(held,expected)
            and sha(source/'samples.npy')==base['samples']
            and first['model'] in [read(source/'request.json')['model_sha256'],
                 read(refinement/'working/surface.json')['outputs']['supported.ply']
                 if (refinement/'working/surface.json').exists() else None],
            'Choose the primary refinement and its own sample split')
    near=labels!=''
    rows={}
    for k in np.unique(labels[near]):
        use=labels==k
        rows[str(k)]=overlap(a[use],b[use],limit)
        subset=use&held
        rows[str(k)]['held']=overlap(a[subset],b[subset],limit) if subset.any() else None
    result=dict(primary=first,alternate=second,source=base,split=sha(refinement/'split.npz'),
                code=sha(Path(__file__)),sections=rows,min_improvement_pct=limit,
                overall=overlap(a[near],b[near],limit),
                held=overlap(a[near&held],b[near&held],limit) if (near&held).any() else None,
                merged=False)
    write(out,result)
    print(result['overall'])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('primary','alternate','refinement','out'):
        parser.add_argument(key,type=Path)
    parser.add_argument('--min-improvement-pct',type=float,default=5.)
    from .storage import parse_paths
    args=parse_paths(parser)
    compare(args.primary,args.alternate,args.refinement,args.out,args.min_improvement_pct)

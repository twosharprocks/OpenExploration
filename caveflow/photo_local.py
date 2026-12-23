"""Resolve group-wide abstentions into local support and A-only control blocks."""
from pathlib import Path
import argparse
import numpy as np
from .recovery_mesh import get_mesh, read, sha, write
from .photo_checks import agreement, sample, evaluate
from .refine_evidence import require


def components(faces):
    """Deterministic connected components through shared edges, not corners."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    count=len(faces)
    edges=np.sort(faces[:,[[0,1],[1,2],[2,0]]],axis=2).reshape(-1,2)
    keys=edges[:,0].astype(np.int64)*(int(faces.max())+1)+edges[:,1]
    order=np.argsort(keys)
    same=keys[order[1:]]==keys[order[:-1]]
    a,b=order[1:][same]//3,order[:-1][same]//3
    graph=coo_matrix((np.ones(len(a)),(a,b)),shape=(count,count))
    return connected_components(graph,directed=False)[1]


def blocks(x,labels,dist,width=.4,minimum=8):
    # These groups depend only on A, never on B's result.
    cells=np.floor(x/width).astype(np.int64)
    summary={}
    for name in sorted(set(labels)):
        ids=np.flatnonzero(labels==name)
        _,inv,counts=np.unique(cells[ids],axis=0,return_inverse=True,return_counts=True)
        order=ids[np.argsort(inv.reshape(-1))]
        groups=np.split(order,np.cumsum(counts)[:-1])
        good=both=shifted=eligible=0
        for ix in groups:
            if len(ix)<minimum:
                continue
            eligible+=1
            med,p90=np.quantile(dist[:,ix],[.5,.9],axis=1)
            ok=(med<=.04)&(p90<=.10)
            good+=int(ok[0])
            shifted+=int(ok[1:].sum())
            both+=int(ok[0] and not ok[1:].any())
        summary[name]=dict(eligible=eligible,match=good,distinct=both,shifted_pass=shifted)
    return summary


def close_to_patch(pts,tri,limit=.10):
    """Point-to-triangle distance test, including projections onto edges."""
    found=np.zeros(len(pts),bool)
    ids=np.flatnonzero(((pts>=tri.min((0,1))-limit)&(pts<=tri.max((0,1))+limit)).all(1))
    p=pts[ids]
    if not len(p):
        return found
    for t in tri:
        n=np.cross(t[1]-t[0],t[2]-t[0])
        length=np.linalg.norm(n)
        if length==0:
            continue
        n/=length
        inside=abs((p-t[0])@n)<=limit
        for start,end in zip(t,np.roll(t,-1,axis=0)):
            edge=end-start
            offset=p-start
            inside&=(offset@np.cross(n,edge)>=0)
            foot=np.clip((offset@edge)/(edge@edge),0,1)
            found[ids]|=np.linalg.norm(offset-foot[:,None]*edge,axis=1)<=limit
        found[ids]|=inside
    return found


def run(audit,controls,out):
    record=read(audit/'audit.json')
    frozen=read(controls/'frozen.json')
    require(sha(controls/'frozen.json')==record['held_out']['frozen'] and
            sha(controls/'samples.npz')==frozen['samples'] and
            all(sha(audit/k)==h for k,h in record['evidence'].items()),'Changed audit inputs')
    z=np.load(controls/'samples.npz')
    hold=np.load(audit/'holdout.npz')
    section=blocks(z['x'],z['labels'],hold['dist'])
    pairs=dict(np.load(audit/'pairs.npz'))
    baseline=np.load(audit/'distances.npz')['_baseline']
    files=read(audit/'measure.json')
    data=dict(np.load(audit/'proof.npz'))
    result={}
    for i,name in enumerate(data['patches']):
        path=Path(files[name]['path'])
        require(sha(path)==files[name]['sha'],'Patch changed')
        x,_,f=get_mesh(path)
        pts,_=sample(x,f)
        sl=slice(i*len(pts),(i+1)*len(pts))
        require(np.array_equal(pts,data['xyz'][sl]),'Sampling changed')
        tri=x[f].astype(float)
        area=np.linalg.norm(np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]),axis=1)/2
        # Replay the frozen area-weighted sampling order.
        chosen=np.random.default_rng(361).choice(len(f),len(pts),p=area/area.sum())
        hit,veto,_=data['depth'][:,:,sl].sum(0)
        conflict=veto>np.maximum(1,hit)
        group=components(f)
        mask=(pairs['labels']==name)&(baseline>.10).all(axis=0)
        components_report=[]
        for part in range(group.max()+1):
            subset=group[chosen]==part
            row=dict(id=part,faces=int((group==part).sum()),area_m2=float(area[group==part].sum()),
                     samples=int(subset.sum()))
            if subset.sum()<64:
                row.update(status='too_few_samples')
            else:
                checks=data['checks'][:,:,sl][:,:,subset]
                within=np.stack([close_to_patch(pairs[k][mask],tri[group==part]) for k in 'AB'])
                stats=evaluate(checks[0],checks[1:],baseline[:,mask],np.where(within,0.,1.),
                               conflict[subset].mean())
                row.update(status=stats['status'],shape=stats['shape'],paired_gain=stats['paired_gain'])
            components_report.append(row)
        result[name]=components_report
    write(out,dict(audit=sha(audit/'audit.json'),code=sha(Path(__file__)),blocks=section,components=result))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('audit','controls','out'):
        p.add_argument(name,type=Path)
    from .storage import parse_paths
    args=parse_paths(p)
    run(args.audit,args.controls,args.out)

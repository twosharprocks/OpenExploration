"""Additive experimental photograph meshes and paired reference comparisons."""
import numpy as np
from .progress_join import connected,supported
from .progress_patch import triangles,recheck,unique_samples
from .refine_evidence import require
from .coverage_stop import decision

def screen(batch,valid,X,R):
    xyz,rgb,src,obs,delta=batch
    require(src.shape==(len(xyz),3) and np.all((src>=0)&(src<len(valid))),'Invalid observation')
    keep=valid[src].all(1)&(np.diff(np.sort(src,axis=1),axis=1)>0).all(1)
    checks=[]
    for i in range(0,len(src),50000):
        sl=slice(i,i+50000)
        checks.append(recheck(xyz[sl],src[sl],obs[sl],X,R)[0])
    select=keep&np.concatenate(checks)
    return tuple(v[select] for v in batch),dict(raw=len(src),eligible=int(keep.sum()),passed=int(select.sum()))

def assemble(batches,valid,locked,X,rim):
    # Never move a fixed vertex. Exclude overlaps with the fixed model.
    xyz,rgb,src,obs,delta=[np.concatenate(x) for x in zip(*batches)]
    idx=unique_samples(src,obs,delta)
    xyz,rgb,src,obs,delta=[v[idx] for v in (xyz,rgb,src,obs,delta)]
    edges=supported(src,xyz)
    labels,attached,stats=connected(valid,locked,edges)
    ok=(labels[src]==labels[src[:,:1]]).all(1)
    ok&=rim.query(xyz,workers=4,distance_upper_bound=.04)[0]>=.04
    xyz,rgb,src,obs,delta=[v[ok] for v in (xyz,rgb,src,obs,delta)]
    f=triangles(xyz,src,obs,X)
    if not len(f):
        return xyz,rgb,f,np.zeros(0,bool),src,stats
    # Retain one triangle per small centroid cell in overlap regions.
    ctr=xyz[f].mean(1)
    order=np.argsort(delta[f].max(1),kind='stable')
    _,ids=np.unique(np.floor(ctr[order]/.0125),axis=0,return_index=True)
    f=f[order[ids]]
    reachable=attached[src[f[:,0],0]]
    stats.update(photos=int(len(np.unique(src[f]))),triangle_count=len(f),tied_triangles=int(reachable.sum()))
    return xyz,rgb,f,reachable,src,stats

def distances(q,X,F):
    """Upper bound to triangle distance. Include centroids and edge midpoints."""
    from scipy.spatial import cKDTree
    if not len(F):return np.full(len(q),1.)
    a,b,c=X[F].transpose(1,0,2)
    samples=np.vstack((X[np.unique(F)],(a+b+c)/3,(a+b)/2,(b+c)/2,(c+a)/2))
    d=cKDTree(samples).query(q,workers=5,distance_upper_bound=.101)[0]
    return np.minimum(d,1.)

def compare(a,b,times,step=240,minimum=5):
    times=np.asarray(times)
    require(times.shape==a.shape and step>0,'Missing reference sectors')
    sections={}
    for k in np.unique(times//step):
        use=times//step==k
        sections[str(int(k)*step)]=decision(a[use],b[use],True,minimum)
    return dict(all=decision(a,b,True,minimum),sections=sections)

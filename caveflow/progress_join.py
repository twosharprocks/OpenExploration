"""Trace actual overlap back to locked cameras, without joining by distance alone."""
from pathlib import Path
import numpy as np
from .recovery_mesh import read,sha
from .refine_evidence import require

def connected(valid,locked,edges):
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    valid=np.asarray(valid,bool)
    locked=np.asarray(locked,bool)
    pairs=np.array(edges,dtype=int).reshape(-1,2)
    require(valid.ndim==1 and locked.shape==valid.shape and np.all((pairs>=0)&(pairs<len(valid))),"Invalid graph")
    pairs=pairs[valid[pairs].all(1)]
    graph=coo_matrix((np.ones(len(pairs)),pairs.T),shape=(len(valid),)*2)
    _,labels=connected_components(graph,directed=False)
    attached=valid & np.isin(labels,labels[locked&valid])
    count=np.bincount(labels)
    stats=dict(eligible=int(valid.sum()),fixed=int((valid&locked).sum()),edges=len(pairs),
               with_edges=int((count[labels]>1).sum()),groups=int(sum(count>1)),anchored=int(attached.sum()),
               extra=int(sum(attached&~locked)),largest=int(max(count,default=0)))
    return labels,attached,stats

def matches(root,folder,manifest):
    data=read(root/folder/'done.json')
    require(data['views']==sha(root/manifest),'Changed camera metadata')
    result=[]
    for b,h in data['files'].items():
        file=root/folder/b
        require(sha(file)==h,'Changed match block')
        with np.load(file) as z:
            pair=z['ids'][:,[0,2]]
            xyz=z['xyz']
        for ix in np.split(np.arange(len(pair)),np.flatnonzero((np.diff(pair,axis=0)!=0).any(1))+1):
            if len(ix)>=12 and len(np.unique(np.floor(xyz[ix]/.25),axis=0))>=4:
                result.append(tuple(pair[ix[0]]))
    return result

def witnesses(root,folder,manifest):
    done=read(root/folder/'done.json')
    require(done['views']==sha(root/manifest),'Changed depth inputs')
    blocks=[]
    for name,d in done['stats'].items():
        if not d['points']: continue
        f=root/folder/name
        require(sha(f)==d['sha'],'Changed depth block')
        with np.load(f) as z:
            blocks.append(tuple(z[k] for k in ('xyz','rgb','src','obs','delta')))
    require(bool(blocks),'No depth witnesses')
    return tuple(np.concatenate(x) for x in zip(*blocks))

def supported(src,xyz):
    # Both neighbours had to agree with the centre for each retained point.
    pairs=np.vstack((src[:,[0,1]],src[:,[0,2]]))
    pairs.sort(axis=1)
    order=np.lexsort(pairs.T[::-1])
    cuts=np.flatnonzero((np.diff(pairs[order],axis=0)!=0).any(1))+1
    return [tuple(pairs[ix[0]]) for ix in np.split(order,cuts)
            if len(ix)>=12 and len(np.unique(np.floor(xyz[ix%len(src)]/.25),axis=0))>=4]

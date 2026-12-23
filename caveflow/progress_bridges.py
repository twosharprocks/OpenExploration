"""Test nearby disconnected groups. Proximity only selects pairs to check."""
import numpy as np

def propose(x,r,labels,valid,width=4):
    from scipy.spatial import cKDTree
    tree=cKDTree(x)
    f=r[:,:,2]
    pairs=set()
    for a in np.flatnonzero(valid):
        keys=np.array(tree.query_ball_point(x[a],3.6))
        keys=keys[(labels[keys]!=labels[a]) & valid[keys]]
        dot=f[keys]@f[a]
        d=np.linalg.norm(x[keys]-x[a],axis=1)
        use=(d>.09)&(dot>.22)
        if not use.any():continue
        dist=np.minimum.reduce([np.linalg.norm(x[keys]-x[a]+z*(f[keys]-f[a]),axis=1) for z in (1.,2.3,3.4)])
        rank=dist+.4*np.abs(d-.48)-.45*dot
        order=np.argsort(np.where(use,rank,np.inf),kind='stable')
        for b in keys[order[:min(width,sum(use))]]:
            pairs.add(tuple(sorted((int(a),int(b)))))
    return sorted(pairs)

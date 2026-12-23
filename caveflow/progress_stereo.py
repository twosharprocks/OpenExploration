"""Photographic depth checks for calibrated overlapping windows. No reference surface input."""
from pathlib import Path
from functools import lru_cache
from itertools import combinations
from concurrent.futures import ThreadPoolExecutor
import shutil
import numpy as np
from .progress_features import rotation, rectification
from .progress_pairs import directions, cross
from .refine_evidence import require
from .recovery_mesh import read,sha,write

def project(x,c,R):
    q=(x-c)@R
    return q[:,:2]*410/np.maximum(q[:,2:],.01)+[348.,304.5],q[:,2]

def agree(P,U,V,T):
    # Retain the best corroborated estimate. No averaging across two depth layers.
    n=P.shape[1]
    cost=np.full(n,np.inf)
    choice=np.zeros((n,2),int)
    for a,b in combinations(range(len(P)),2):
        diff=np.linalg.norm(P[a]-P[b],axis=1)
        keep=V[a]&V[b]&(diff<.06)&(diff<.035*T[a])&(diff<.035*T[b])
        rank=diff+.001*(U[a]+U[b])
        ok=keep&(rank<cost)
        choice[ok]=a,b
        cost[ok]=rank[ok]
    ids=np.flatnonzero(np.isfinite(cost))
    return ids,choice[ids]

class Survey:
    def __init__(self,root,blocks,manifest='views.json'):
        self.root=root
        s=read(root/manifest)
        images=s['images']
        self.maps={k:rectification(p) for k,p in s['params'].items()}
        self.names=list(images)
        self.cam=[r['cam'] for r in images.values()]
        self.X=np.array([r['center'] for r in images.values()])
        self.R=np.stack([rotation(r) for r in images.values()])
        self.donors=[{} for _ in self.names]
        for path in blocks:
            with np.load(path) as z:
                ids,points=z['ids'],z['xyz']
            split=np.flatnonzero(np.any(np.diff(ids[:,[0,2]],axis=0),axis=1))+1
            for rows,x in zip(np.split(ids,split),np.split(points,split)):
                if len(x)<10:continue
                a,b=rows[0,[0,2]]
                if len(np.unique(np.floor(x/.25),axis=0))<4:continue
                self.donors[a][int(b)]=x
                self.donors[b][int(a)]=x

    @lru_cache(maxsize=160)
    def image(self,k):
        import cv2
        n=self.names[k]
        path=self.root/'photos'/(n+'.jpg')
        require(sha(path)==read(self.root/'receipts'/(n+'.json'))['sha'],'Changed photo')
        src=cv2.imread(str(path),cv2.IMREAD_REDUCED_COLOR_2)
        im=cv2.remap(src,*self.maps[self.cam[k]],cv2.INTER_LINEAR)
        gray=cv2.cvtColor(im,cv2.COLOR_BGR2GRAY)
        return im,cv2.createCLAHE(2.5,(8,8)).apply(gray)

    def depth(self,k,step=5,limit=5):
        from scipy.spatial import cKDTree
        import cv2
        require(type(step) is int and 2<=step<=16 and type(limit) is int and 2<=limit<=12,'Invalid depth settings')
        sources=sorted(self.donors[k],key=lambda x:-len(self.donors[k][x]))[:limit]
        if len(sources)<2:return None
        im,gray=self.image(k)
        x,R=self.X[k],self.R[k]
        yy,xx=np.mgrid[15:595:step,15:681:step]
        ok=(im[yy,xx].max(2)>14)&(gray[yy,xx]<251)
        q=np.column_stack([xx[ok],yy[ok]]).astype('f')
        if not len(q):return None
        rays=directions(q,R)
        P=[];U=[];V=[];T=[];views=[];pix=[]
        for j in sources:
            xy,z=project(self.donors[k][j],x,R)
            gap,idx=cKDTree(xy).query(q)
            depth=z[idx]
            seed=(np.column_stack([(q-[348,304.5])/410.,np.ones(len(q))])*depth[:,None])@R.T+x
            pred,z1=project(seed,self.X[j],self.R[j])
            use=np.flatnonzero((gap<75)&(z1>.15)&((pred>[12,12])&(pred<[683,596])).all(1))
            if len(use)<20:continue
            other=self.image(j)[1]
            def track(a,b,q1,q2):
                v,ok,e=cv2.calcOpticalFlowPyrLK(a,b,q1,q2,winSize=(15,15),maxLevel=2,
                    flags=cv2.OPTFLOW_USE_INITIAL_FLOW,criteria=(3,15,.03))
                return v,ok[:,0]>0,e[:,0]
            u=q[use]
            v,valid,err=track(gray,other,u,pred[use].astype('f'))
            valid&=(err<18)&(np.linalg.norm(v-pred[use],axis=1)<38)&((v>12)&(v<[683,596])).all(1)
            use=use[valid];v=v[valid];u=u[valid];err=err[valid]
            if len(u)<8:continue
            back,valid,_=track(other,gray,v,u.copy())
            pts,accept=cross(x,rays[use],self.X[j],directions(v,self.R[j]))
            accept&=valid&(np.linalg.norm(back-u,axis=1)<.9)
            if sum(accept)<6:continue
            mask=use[accept]
            p=np.zeros((len(q),3));p[mask]=pts[accept]
            good=np.zeros(len(q),bool);good[mask]=True
            e=np.zeros(len(q));e[mask]=err[accept]
            pixel=np.zeros_like(q);pixel[mask]=v[accept]
            P.append(p);U.append(e);V.append(good);T.append(np.linalg.norm(p-x,axis=1))
            views.append(j);pix.append(pixel)
        if len(P)<2:return None
        P=np.array(P)
        ids,pick=agree(P,np.array(U),np.array(V),np.array(T))
        if not len(ids):return None
        a,b=pick.T
        p1=P[a,ids];p2=P[b,ids]
        xyz=(p1+p2)*.5
        rgb=im[q[ids,1].astype(int),q[ids,0].astype(int),::-1]
        pix=np.array(pix)
        obs=np.column_stack((q[ids],pix[a,ids],pix[b,ids]))
        src=np.column_stack((np.full(len(ids),k),np.array(views)[pick]))
        return xyz.astype('f'),rgb,src.astype('i4'),obs.astype('f'),np.linalg.norm(p1-p2,axis=1).astype('f')

def run(root,output,blocks,workers=6,manifest='views.json',extra=()):
    import cv2
    cv2.setNumThreads(1)
    engine=Survey(root,list(blocks)+list(extra),manifest)
    if extra:
        base=read(root/'views.json')['images']
        new=read(root/manifest)['images']
        require(list(base)==list(new)[:len(base)] and all(new[k]==v for k,v in base.items()),'Changed base views')
    output.mkdir()
    stats={}
    with ThreadPoolExecutor(workers) as pool:
        for block in blocks:
            first=int(block.stem)*100
            require(shutil.disk_usage(root).free>52*2**30,'Low disk')
            indices=range(first,min(first+100,len(engine.names)))
            if extra:
                indices=[k for k in indices if k>=len(base) or any(j>=len(base) for j in engine.donors[k])]
            items=[x for x in pool.map(engine.depth,indices) if x is not None]
            if not items:
                stats[block.name]=dict(images=0,points=0)
                continue
            path=output/block.name
            xyz,rgb,src,obs,delta=[np.concatenate(y) for y in zip(*items)]
            with path.open('xb') as stream:np.savez_compressed(stream,xyz=xyz,rgb=rgb,src=src,obs=obs,delta=delta)
            stats[block.name]=dict(images=len(items),points=len(xyz),sha=sha(path))
            print(block.stem,len(items),len(xyz),round(float(np.median(delta)),4),flush=True)
    write(output/'done.json',dict(code=sha(Path(__file__)),views=sha(root/manifest),stats=stats,
                                 extra={b.name:sha(b) for b in extra},
                                 matches={b.name:sha(b) for b in blocks}))

"""Staged calibrated photographs for a progressive underwater comparison."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from .recovery_mesh import read,sha,write
from .refine_evidence import require


def rotation(camera):
    q=np.array(camera['rotation'],float)
    require(q.shape==(3,3) and np.allclose(q.T@q,np.eye(3),atol=1e-6) and
            abs(np.linalg.det(q)-1)<1e-6,'Check camera orientation')
    return q


def rectification(params,shape=(696,609)):
    import cv2
    fx,fy,cx,cy,k1,k2,p1,p2,k3,*tail=params
    K=np.array([[fx,0,cx],[0,fy,cy],[0,0,1]],float)/2
    K[2,2]=1
    target=np.array([[410.,0,348.],[0,410.,304.5],[0,0,1]])
    return cv2.initUndistortRectifyMap(K,np.array([k1,k2,p1,p2,k3,*tail]),None,
                 target,shape,cv2.CV_16SC2)


def run(root,workers=7,manifest='views.json',start=0):
    import cv2,time,shutil
    cv2.setNumThreads(1)
    data=read(root/manifest)
    images=data['images']
    dest=root/'features'
    dest.mkdir(exist_ok=True)
    maps={k:rectification(par) for k,par in data['params'].items()}
    def process(n):
        rec=images[n]
        item=dest/(n+'.npz')
        if item.exists():
            return
        p=root/'photos'/(n+'.jpg')
        receipt=root/'receipts'/(n+'.json')
        for _ in range(900):
            if receipt.exists() and receipt.stat().st_size>100:break
            time.sleep(1)
        h=read(receipt)['sha']
        require(sha(p)==h and shutil.disk_usage(root).free>53*2**30,'Check input and disk')
        raw=cv2.imread(str(p),cv2.IMREAD_REDUCED_COLOR_2)
        require(raw.shape==(609,696,3),'Check photo dimensions')
        bgr=cv2.remap(raw,*maps[rec['cam']],cv2.INTER_LINEAR)
        gray=cv2.cvtColor(bgr,cv2.COLOR_BGR2GRAY)
        norm=cv2.createCLAHE(2.5,(8,8)).apply(gray)
        mask=cv2.erode((gray>5).astype('u1')*255,np.ones((7,7),np.uint8))
        mask[:10]=mask[-10:]=0
        mask[:,:10]=mask[:,-10:]=0
        kp,des=cv2.SIFT_create(nfeatures=1250,contrastThreshold=.024,edgeThreshold=12).detectAndCompute(norm,mask)
        xy=np.array([k.pt for k in kp],np.float32).reshape(-1,2)
        if des is None:des=np.zeros((0,128),np.float32)
        with item.open('xb') as f:np.savez(f,xy=xy,des=des.astype('u1'),sha=h)
    with ThreadPoolExecutor(workers) as pool:
        for k,_ in enumerate(pool.map(process,list(images)[start:])):
            if (k+1)%300==0:print(k+1,flush=True)
    write(dest/('done.json' if not start else 'from-'+str(start)+'.json'),
          dict(views=sha(root/manifest),code=sha(Path(__file__)),count=len(images)-start))

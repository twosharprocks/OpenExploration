"""Sparse front-camera observations for checking laser registration, never for replacing it."""
from pathlib import Path
import argparse
import hashlib
import struct
import json
import numpy as np
from .raven import messages, sensor_header, inspect
from .__main__ import write


class HashReader:
    def __init__(self,stream):
        self.stream=stream
        self.hash=hashlib.sha256()

    def read(self,n):
        data=self.stream.read(n)
        self.hash.update(data)
        return data

    def tell(self):
        return self.stream.tell()


def extract(bag,calibration,output,interval=1.5,expected=None):
    import cv2
    cv2.setNumThreads(1)
    if output.exists() or output.resolve().is_relative_to(bag.resolve().parent):
        raise ValueError('Use a new work directory outside the capture folder')
    if interval<=0:
        raise ValueError('Positive interval required')
    cal=json.loads(calibration.read_bytes())
    info=cal['camera_info']['front']
    extrinsic=np.array(cal['out_put']['front']['transform_matrix'])
    intr=np.array(info['K']).reshape(3,3)
    dst=np.array([[330.,0.,400.],[0.,330.,400.],[0.,0.,1.]])
    remap=cv2.fisheye.initUndistortRectifyMap(intr,np.array(info['coeff']),np.eye(3),dst,(800,800),cv2.CV_32FC1)
    idx=inspect(bag)['connections']
    if len(idx)!=1 or list(idx.values())[0]['type']!='sensor_msgs/CompressedImage':
        raise ValueError('Expect one front CompressedImage topic')
    sift=cv2.SIFT_create(nfeatures=480,contrastThreshold=.025)
    clock=[];points=[];desc=[];counts=[];all_stamps=[]
    with bag.open('rb',buffering=4194304) as f:
        reader=HashReader(f)
        for _,recv,data in messages(reader,{int(k):'front' for k in idx}):
            seq,t,frame,i=sensor_header(data)
            if all_stamps and t<=all_stamps[-1]:
                raise ValueError('Camera timestamps reversed')
            all_stamps.append(t)
            if clock and t-clock[-1]<interval*1e9:continue
            i+=4+struct.unpack_from('<I',data,i)[0]
            length,=struct.unpack_from('<I',data,i)
            if len(data)!=i+4+length:raise ValueError('Bad image length')
            im=cv2.imdecode(np.frombuffer(data[i+4:],np.uint8),cv2.IMREAD_REDUCED_GRAYSCALE_2)
            if im is None:raise ValueError('Missing image')
            raw=cv2.rotate(im,cv2.ROTATE_90_COUNTERCLOCKWISE)
            grey=cv2.remap(raw,remap[0]*.5,remap[1]*.5,cv2.INTER_LINEAR)
            grey=cv2.createCLAHE(3,(8,8)).apply(grey)
            kp,des=sift.detectAndCompute(grey,None)
            clock.append(t);counts.append(len(kp))
            if kp:
                points.extend([q.pt for q in kp])
                desc.append(des.astype(np.uint8))
        while reader.read(2**20):pass
    digest=reader.hash.hexdigest()
    if expected and expected!=digest:
        raise ValueError('Image bag digest mismatch')
    if not desc or len(all_stamps)!=list(idx.values())[0]['messages']:
        raise ValueError('Insufficient camera observations')
    output.mkdir(parents=True)
    np.savez(output/'camera.npz',K=dst,extrinsic=extrinsic,stamp=np.array(clock),
             uv=np.array(points,dtype='f4'),sift=np.vstack(desc),counts=counts,all_stamps=all_stamps)
    result=dict(sha256=digest,interval=interval,selected=len(clock),frames=len(all_stamps),
                features=len(points),calibration_sha256=hashlib.sha256(calibration.read_bytes()).hexdigest())
    write(output/'camera.json',result)
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('bag','calibration','output'):
        p.add_argument(name,type=Path)
    p.add_argument('--interval',type=float,default=1.5)
    p.add_argument('--sha256',dest='expected')
    from .storage import parse_paths
    print(extract(**vars(parse_paths(p, raw="bag calibration", derivatives="output"))))

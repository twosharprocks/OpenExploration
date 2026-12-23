"""Read a supported Insta360 telemetry trailer without loading the video into memory."""
import struct
import io
import numpy as np


def _fields(data):
    f=io.BytesIO(data)
    def integer():
        n=0
        for shift in range(0,70,7):
            b=f.read(1)
            if not b:
                raise ValueError("Incomplete varint")
            n|=(b[0]&127)<<shift
            if b[0]<128:
                return n
        raise ValueError("Oversize varint")
    result={}
    while f.tell()<len(data):
        k=integer()
        w=k&7
        if not w:
            value=integer()
        else:
            size=integer() if w==2 else {1:8,5:4}.get(w)
            if size is None or size>len(data)-f.tell():
                raise ValueError("Bad field")
            value=f.read(size)
        result[k>>3]=value
    return result


def telemetry(path):
    """Return sensor times relative to first video frame, rad/s and g for 20-byte samples."""
    with path.open("rb") as f:
        end=f.seek(-72,2)
        footer=f.read(72)
        if footer[-32:]!=b"8db42d694ccc418790edff439fe026bf":
            raise ValueError("Unsupported video trailer")
        start=end+72-struct.unpack_from("<I",footer,32)[0]
        f.seek(end-6)
        _,kind,n=struct.unpack("<BBI",f.read(6))
        if kind or start<0 or n>655360 or n%10 or end-6-n<start:
            raise ValueError("Bad telemetry index")
        f.seek(end-6-n)
        records={}
        for key,fmt,size,offset in struct.iter_unpack("<BBII",f.read(n)):
            if key in (1,3,4):
                if start+offset+size>end or key in records or size>512*1024**2:
                    raise ValueError("Malformed or split telemetry")
                f.seek(start+offset)
                records[key]=f.read(size)
    if set(records)!={1,3,4}:
        raise ValueError("Missing metadata, exposure or IMU record")
    meta=_fields(records[1])
    cfg=_fields(meta[65])
    if meta[62]!=1 or not (0<cfg[2]<=8000 and 0<cfg[1]<=128):
        raise ValueError("Unsupported IMU format")
    raw=np.frombuffer(records[3],dtype=[('t','<u8'),('a','<u2',3),('g','<u2',3)])
    exp=np.frombuffer(records[4],dtype=[('t','<u8'),('e','<f8')])
    frame=(exp['t'].astype(float)-meta[24])*1e-6
    t=(raw['t'].astype(float)-meta[24])*1e-6
    if len(frame)<2 or len(t)<20 or np.min(abs(frame))>.02 or np.any(np.diff(t)<=0):
        raise ValueError("Check video clock, ordering and frame origin")
    return dict(t=t,gyro=np.deg2rad((raw['g'].astype(float)-32768)*cfg[2]/32768),
                accel=(raw['a'].astype(float)-32768)*cfg[1]/32768,frame=frame)

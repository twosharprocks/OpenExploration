"""Small stationary scanner recording. No field data or external programs required."""
from pathlib import Path
import struct
import tempfile
import unittest
import importlib.util
import numpy as np
from caveflow.model import read_ply


def u(n):
    return struct.pack('<I',n)


def stamp(ns):
    return u(ns//10**9)+u(ns%10**9)


def block(buf):
    return u(len(buf))+buf


def fields(**items):
    return block(b''.join(block(k.encode()+b'='+v) for k,v in items.items()))


def recording():
    def head(offset):
        return b'#ROSBAG V2.0\n'+fields(op=b'\x03',index_pos=struct.pack('<Q',offset),
                                    conn_count=u(2),chunk_count=u(1))+block(b'')
    def msg(k,i,t,payload):
        return fields(op=b'\x02',conn=u(k),time=stamp(t))+block(u(i)+stamp(t)+block(b'laser')+payload)
    def conn(k,topic):
        return fields(op=b'\x07',conn=u(k),topic=topic)+fields(type=b'sensor_msgs/'+topic)
    a=np.zeros((600,6),dtype='<f4')
    a[:,:3]=np.random.default_rng(101).uniform(-2,2,(600,3))
    a[:,3]=np.arange(600)/6000
    points=u(1)+u(len(a))+u(6)+b''.join(block(s)+u(4*i)+b'\x07'+u(1)
               for i,s in enumerate(b'x y z timestamp intensity ring'.split()))
    points+=b'\0'+u(24)+u(a.nbytes)+block(a.tobytes())+b'\1'
    imu=struct.pack('<37d',*([0.]*27+[9.81]+[0.]*9))
    body=b''
    for i in range(60):
        body+=msg(0,i,i*10**8,points)
        body+=b''.join(msg(1,j,j*5000000,imu) for j in range(20*i,20*i+20))
    chunk=fields(op=b'\x05',compression=b'none',size=u(len(body)))+block(body)
    ix=conn(0,b'PointCloud2')+conn(1,b'Imu')
    ix+=fields(op=b'\x06',chunk_pos=struct.pack('<Q',len(head(0))),start_time=stamp(0),
               end_time=stamp(6000000000),count=u(2))+block(u(0)+u(60)+u(1)+u(1200))
    return head(len(head(0))+len(chunk))+chunk+ix


@unittest.skipUnless(importlib.util.find_spec("scipy"),"Install the raven extra")
class Stationary(unittest.TestCase):
    def test_complete_local_run(self):
        from caveflow.raven_review import review
        from caveflow.__main__ import sha
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);bag=base/'capture'/'station.bag'
            bag.parent.mkdir()
            bag.write_bytes(recording())
            digest=sha(bag)
            with self.assertRaises(ValueError):
                review(bag,base/'bad','0'*64)
            report=review(bag,base/'trial',digest)
            self.assertEqual(report['tracking']['count'],60)
            self.assertLess(report['tracking']['forward_end_m'],.001)
            self.assertGreater(len(read_ply(base/'trial'/'local.ply')[0]),400)
            self.assertEqual(digest,sha(bag))
            with self.assertRaises(ValueError):
                review(bag,base/'trial',digest)

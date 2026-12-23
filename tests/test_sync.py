"""Motion-only matching without expedition imagery or a mounted rig."""
import importlib.util
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
import struct
import numpy as np
from caveflow.insv_imu import telemetry


class Trailer(unittest.TestCase):
    def test_synthetic_trailer(self):
        def var(x):
            return bytes([x]) if x<128 else bytes([128|(x&127)])+var(x>>7)
        config=var(8)+var(16)+var(16)+var(2000)
        meta=var(24<<3)+var(40000)+var(62<<3)+var(1)+var((65<<3)|2)+var(len(config))+config
        frames=b''.join(struct.pack('<Qd',i,1/100) for i in (0,40000,80000))
        gyro=b''.join(struct.pack('<Q6H',i*1000,32768,32768,34816,32768,32768,32768) for i in range(100))
        buf=b'';index=b''
        for tag,payload in [(1,meta),(3,gyro),(4,frames)]:
            index+=struct.pack('<BBII',tag,0,len(payload),len(buf))
            buf+=payload
        buf+=index+struct.pack('<BBI',0,0,len(index))
        footer=bytearray(72)
        struct.pack_into('<I',footer,32,len(buf)+72)
        footer[-32:]=b'8db42d694ccc418790edff439fe026bf'
        with TemporaryDirectory() as folder:
            f=Path(folder)/'test.insv'
            f.write_bytes(buf+footer)
            a=telemetry(f)
            self.assertAlmostEqual(a['t'][0],-.04)
            np.testing.assert_allclose(a['gyro'],0)
            np.testing.assert_allclose(a['accel'][:,2],1)
            f.write_bytes(buf+footer[:-1])
            with self.assertRaises(ValueError):
                telemetry(f)


@unittest.skipUnless(importlib.util.find_spec('scipy'),"Install the raven extra")
class Motion(unittest.TestCase):
    def test_long_clip_two_restarts(self):
        from caveflow.motion_sync import align
        from scipy.spatial.transform import Rotation
        from scipy.ndimage import gaussian_filter1d
        rng=np.random.default_rng(338)
        t=np.arange(0,360,.005)
        g=gaussian_filter1d(rng.normal(size=(len(t),3)),20,axis=0)*3
        mat=Rotation.from_rotvec([.4,-.7,.1]).as_matrix()
        r=np.arange(0,160,.005)
        for lag in [7.123,-183.337]:
            v=np.array([np.interp((r-lag)/1.000077,t,c,left=0,right=0) for c in g.T]).T@mat
            out=align(t,g,r,v+.002+rng.normal(size=v.shape)*.002)
            self.assertAlmostEqual(out['offset_s'],lag,delta=.002)
            self.assertAlmostEqual(out['rate'],1.000077,delta=.00001)
            np.testing.assert_allclose(out['axis_matrix'],mat,atol=.001)
            self.assertLess(out['held_error_s'][1],.003)

    def test_ambiguous_and_dropouts(self):
        from caveflow.motion_sync import align
        t=np.arange(0,120,.01)
        for g in [np.zeros((len(t),3)),np.column_stack((np.sin(t),np.cos(t),np.sin(t*2)))]:
            with self.assertRaises(ValueError):
                align(t,g,t,g)
        with self.assertRaises(ValueError):
            align(t,g,t[::10],g[::10])

    def test_video_coverage(self):
        from caveflow.motion_sync import frame_map
        c=dict(rate=1.,offset_s=-1.)
        pts,s,sec,idx=frame_map(c,np.arange(-3,100)/24,100,24,np.arange(.05,3,.1))
        self.assertEqual(idx[0],-1)
        self.assertEqual(idx[-1],-1)
        self.assertEqual(idx[26],0)
        self.assertAlmostEqual(sec[72],2)
        with self.assertRaises(ValueError):
            frame_map(c,np.arange(100)/24,100,30,np.arange(3))
        with self.assertRaises(ValueError):
            frame_map(c,np.arange(100)/24,101,24,np.arange(3))

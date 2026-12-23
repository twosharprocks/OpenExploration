import unittest
import struct
import importlib.util
import numpy as np
from caveflow.raven import sensor_header, cloud


class RavenPackets(unittest.TestCase):
    def test_ros_header(self):
        data=struct.pack('<4I',11,19,5,3)+b'xyz'
        self.assertEqual(sensor_header(data),(11,19000000005,'xyz',19))
        with self.assertRaises(ValueError):
            sensor_header(data[:-1])

    def test_point_layout(self):
        names=[b'x',b'y',b'z',b'timestamp',b'intensity',b'ring']
        h=struct.pack('<III',1,2,len(names))
        for i,k in enumerate(names):
            h+=struct.pack('<I',len(k))+k+struct.pack('<IBI',i*4,7,1)
        h+=struct.pack('<BIII',0,24,48,48)
        body=struct.pack('<12fB',1,2,3,.057,255,3,float('nan'),0,0,0,0,0,0)
        pts,n=cloud(h+body,0)
        self.assertEqual(n,2)
        np.testing.assert_allclose(pts,[[1,2,3,.057,255,3]])
        with self.assertRaises(ValueError):
            cloud(h+body[:-1],0)


@unittest.skipUnless(importlib.util.find_spec("scipy"),"Install the raven extra")
class RavenMath(unittest.TestCase):
    def test_reciprocal(self):
        from caveflow.track_audit import discrepancy, midpoint
        from caveflow.registration import yaw
        p=np.array([np.column_stack((yaw(i),[i/10,0,0])) for i in range(80)])
        q=yaw(-87)@p
        q[:,:,3]+=[1.,2.,5.]
        d,a=discrepancy(p,q,0,np.arange(len(q)))
        np.testing.assert_allclose(d,0,atol=1e-10)
        np.testing.assert_allclose(a,0,atol=1e-9)
        np.testing.assert_allclose(midpoint(p,q,np.tile([0.,0.,9.8],(80,1)),4),p,atol=1e-10)
        q[-1,1,3]+=1
        self.assertAlmostEqual(discrepancy(p,q,0,79)[0],1)

    def test_network(self):
        from caveflow.scan_network import solve,apply
        from caveflow.registration import yaw
        e=(0,1,0.,0.,yaw(45),np.array([2.,-1.,3.]),np.array([1.,1.,1.]))
        w,d,a=solve(2,[e],np.ones((2,4)))
        self.assertLess(max(d),1.e-7)
        np.testing.assert_allclose(apply(w,1,np.eye(3),np.zeros(3)),yaw(45).T+e[5],atol=1.e-7)
        with self.assertRaises(ValueError):
            solve(3,[e],np.ones((3,4)))

    def test_registration_and_separate_returns(self):
        from caveflow.registration import yaw, register
        from caveflow.rock_test import verify
        def rocks(seed):
            u,v=np.random.default_rng(seed).uniform(-2,2,(2,12000))
            return np.column_stack([u,v,np.sin(u+2*v)+.3*np.cos(3*u-v)+.4*u])
        x=rocks(8)
        r=yaw(60);t=np.array([.44,-.22,.22])
        y=(x-t)@r
        _,rot,c,_=register(x,y,turn=30,limit=5)[0]
        self.assertLess(np.linalg.norm(c-t),.02)
        self.assertLess(np.linalg.norm(r-rot),.02)
        stats=verify(rocks(23),(rocks(24)-t)@r,rot,c)
        self.assertGreater(stats['fixed']['strong'],15)

    def test_disjoint_windows(self):
        from caveflow.raven_pair import window
        with self.assertRaises(ValueError):
            window(None,(11,6))

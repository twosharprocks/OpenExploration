import unittest
import numpy as np
from caveflow.drift import support_mask,held_out,grouped_ids
from caveflow.drift_check import score,intersect,stats


class DriftTests(unittest.TestCase):
    def test_support(self):
        xyz=np.array([[0,0,0],[1,0,0],[0,1,1],[2,1,0],[100,0,0]],float)
        np.testing.assert_array_equal(support_mask(xyz,[13,5,40,12,100]),[1,0,1,1,0])
        with self.assertRaises(ValueError):
            support_mask(xyz,[12])
        with self.assertRaises(ValueError):
            support_mask(xyz*np.nan,[20]*5)

    def test_group_split(self):
        obs=[(12,1,1.01,10),(10,1,1.21,10),(10,2,1,11),
             (8,2,1,11),(5,3,1,11)]
        result={12:8,10:8,8:8,5:5}
        self.assertEqual(grouped_ids(obs),result)
        self.assertEqual(grouped_ids(reversed(obs)),result)
        self.assertNotEqual([held_out(k) for k in range(100)],
                            [held_out(k,2) for k in range(100)])

    def test_two_rocks_and_held_out_cameras(self):
        origins=np.tile([[0.,0.,0.],[2.,0.,0.],[0.,1.,0.],[2.,1.,0.]],(2,1))
        group=np.repeat([0,1],4)
        test=np.array([2,7])
        rocks=np.array([[.1,1.,3.],[-2.,0.,5.]])
        ray=rocks[group]-origins
        ray/=np.linalg.norm(ray,axis=1)[:,None]
        f=np.full(8,1500.)
        np.testing.assert_allclose(intersect(origins,ray,group,2),rocks,atol=1e-12)
        np.testing.assert_allclose(score(origins,ray,group,test,f),0,atol=1e-8)
        bad=origins.copy()
        bad[2,0]+=.1
        bad[7,2]+=10
        err=score(bad,ray,group,test,f)
        self.assertGreater(err[0],10)
        self.assertEqual(stats(err)['invalid'],1)
        self.assertEqual(stats(err)['over10'],2)
        with self.assertRaises(ValueError):
            score(origins,ray,group,test[::-1],f)

    def test_parallel_is_failure(self):
        v=np.tile([0.,0.,1.],(4,1))
        errors=score(np.zeros_like(v),v,np.zeros(4,int),np.array([0]),np.ones(4))
        self.assertEqual(stats(errors)['invalid'],1)
        self.assertIsNone(stats(errors)['median'])

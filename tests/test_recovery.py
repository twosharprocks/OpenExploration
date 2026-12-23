import unittest
from importlib.util import find_spec
import numpy as np

from caveflow.recovery import project, choose, weights
from caveflow.recovery_mesh import supported, review, cluster_filter
from caveflow.recovery_rim import covered, probes
from caveflow.recovery_pool import select


class Recovery(unittest.TestCase):
    def test_seven_probes(self):
        v=np.array([[0.,0.,0.],[.1,0.,0.],[0.,.1,0.]])
        pts,edge,area=probes(v,np.array([[0,1,2]]))
        self.assertEqual(pts.shape,(1,7,3))
        np.testing.assert_allclose(pts[0,-1],v.mean(0))
        self.assertAlmostEqual(area[0],.005)
        dist=np.full((3,7),.04)
        dist[1,4]=.061
        a=np.array([[1,1,1],[0,0,4],[0,0,0]])
        b=np.array([[2,2,2],[0,0,0],[7,7,7]])
        np.testing.assert_equal(select(dist,a,b,np.arange(3),.06),[True,False,False])
        np.testing.assert_equal(covered(*a,*b),[True,True,False])

    def test_occlusion(self):
        p = np.array([[0.,0,1],[0,0,-1],[2,0,1]])
        ids,uv,z = project(p,np.eye(3,4),np.array([25,25,12,12]),[24,24])
        np.testing.assert_equal(ids,[0])
        for distance,expected in [(1.,1.),(.5,0.),(0.,.24)]:
            self.assertAlmostEqual(weights(np.full((24,24),distance),uv,z,1)[0],expected)

    def test_select(self):
        scores = {str(i):np.array([1.,0.]) for i in range(5)}
        tracks = {n:set(range(20)) for n in scores}
        scores["unconnected"] = np.array([100.,100.])
        tracks["unconnected"] = set()
        self.assertEqual(choose(scores,tracks,5),sorted(tracks)[:-1])

    def test_view_gate(self):
        hit = np.array([4,4,4,4,2])
        other = np.array([1,1,0,1,1])
        angle = np.array([5.,1.,8.,6.,9.])
        veto = np.array([0,0,0,3,0])
        np.testing.assert_equal(supported(hit,veto,angle,other,0),[True,False,False,False,False])

    @unittest.skipUnless(find_spec("scipy"),"surfaces extra")
    def test_detached(self):
        tri = np.array([[0,1,2],[2,1,3],[4,5,6]])
        np.testing.assert_equal(cluster_filter(tri,np.ones(3),np.array([True,True,False])),
                                [True,True,False])

    def test_blind_gain_and_reference(self):
        d = np.array([.02,.02,.03])
        before = np.array([.12,.14,.04])
        test = np.array([True,False,True])
        self.assertTrue(review(d,before,d,test)["passed"])
        self.assertFalse(review(d,before,d,test,intersections=1)["passed"])
        self.assertFalse(review(d,before,before,test)["passed"])
        self.assertFalse(review(np.array([.01,.02,.25]),before,d,test)["passed"])
        with self.assertRaises(ValueError):
            review(d,before,d,~np.ones(3,bool))

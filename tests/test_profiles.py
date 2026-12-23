import unittest
import numpy as np
from caveflow.profiles import cut,suggest


class Profiles(unittest.TestCase):
    def test_mesh(self):
        pts=np.array([[0.,-1,0],[4.,1,2],[0.,1,0]])
        got=cut(pts,1,0,(-5,5),faces=np.array([[0,1,2]]))
        np.testing.assert_allclose(got,[[[2,1],[0,0]]])
        self.assertEqual(0,len(cut(pts,1,2,(-5,5),faces=np.array([[0,1,2]]))))

    def test_limits(self):
        pts=np.array([[1.,-1,1],[1.07,1,2],[1.,5,0]])
        np.testing.assert_allclose(cut(pts,0,1,(-3,3)),[[1.,1.]])
        self.assertEqual([],suggest(pts,None))
        with self.assertRaises(ValueError):
            cut(pts,1,0,(1,0))

    def test_direction(self):
        x,y=np.meshgrid(np.linspace(-1,1,55),np.arange(201)*.05)
        z=x*x
        rows=suggest(np.c_[x.ravel(),y.ravel(),z.ravel()],None)
        self.assertEqual([1,1,1],[q[0] for q in rows])
        self.assertEqual([2.5,5.,7.5],[q[1] for q in rows])

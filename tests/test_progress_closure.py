import unittest
import numpy as np
from caveflow.progress_closure import compare_centres, similarity, rock_frame, closure

class TestClosure(unittest.TestCase):
    def test_withheld(self):
        x=np.random.default_rng(9).normal(size=(24,3))
        R=np.array([[0.,-1,0],[1,0,0],[0,0,1]])
        a=np.tile(np.eye(3),(len(x),1,1))
        y=1.7*x@R+[5,-1,2]
        y[12:,1]+=.32
        (s,r,t),d,angle=compare_centres(x,y,a,R.T@a,np.arange(len(x))<12)
        self.assertAlmostEqual(s,1.7)
        np.testing.assert_allclose(d[12:,1],-.32)
        self.assertLess(max(angle),1e-4)
        with self.assertRaises(ValueError):compare_centres(x,y,a,a,np.ones(len(x),bool))

    def test_weak_controls(self):
        x=np.column_stack((np.arange(20),np.zeros((20,2))))
        with self.assertRaises(ValueError):similarity(x,x)
        with self.assertRaises(ValueError):rock_frame(x[:10],x[:10])

    def test_equal_area(self):
        x=np.random.default_rng(21).normal(size=(25,3))*3
        x=np.vstack((x,np.repeat(x[:1],200,axis=0)))
        (s,r,t),used,total=rock_frame(x,x*.7)
        self.assertAlmostEqual(s,.7)
        self.assertEqual(used,25)
        self.assertEqual(total,25)

    def test_bad_cells(self):
        x=np.zeros((100,3));x[:20,1]=np.arange(20)
        e=np.zeros(100);e[2:6]=.25
        self.assertFalse(closure(e*0,e*0,x,e)['passes'])
        self.assertTrue(closure(e*0,e*0,x,e*0)['passes'])
        self.assertFalse(closure(e*0,e*0,x*0,e*0)['passes'])
        self.assertFalse(closure(e*0,e*0+3,x,e*0)['passes'])

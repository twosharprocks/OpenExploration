import unittest
from importlib.util import find_spec
import numpy as np
from caveflow.progress_join import connected,supported
from caveflow.progress_patch import triangles,recheck,unique_samples
from caveflow.progress_review import compare
from caveflow.progress_bridges import propose
from caveflow.progress_stereo import agree,project


class TestProgress(unittest.TestCase):
    def test_extend_pairs(self):
        from caveflow.progress_extend import pairs
        rows={n:dict(time=t,cam=c,old=o) for n,t,c,o in
              [('a',0,1,True),('b',1,1,True),('c',2,2,False),('d',10,1,False),('e',22,1,False)]}
        self.assertEqual(pairs(rows),[('a','c'),('a','d'),('b','c'),('b','d')])

    @unittest.skipUnless(find_spec('scipy'),'surface dependencies')
    def test_chain_break(self):
        valid=[True,True,False,True,True]
        _,linked,s=connected(valid,[True,False,False,False,False],[(0,1),(1,2),(2,3),(3,4)])
        self.assertEqual(s['edges'],2)
        self.assertEqual(linked.tolist(),[True,True,False,False,False])
        with self.assertRaises(ValueError):connected(valid,valid,[(0,-1)])

    def test_scattered(self):
        src=np.tile([0,1,2],(12,1))
        self.assertFalse(supported(src,np.zeros((12,3))))
        self.assertEqual(len(supported(src,np.arange(36).reshape(12,3))),2)
        self.assertFalse(supported(np.empty((0,3),int),np.empty((0,3))))

    def test_two_rays(self):
        X=np.array([[0.,0,0],[.25,0,0],[-.25,0,0]])
        R=np.tile(np.eye(3),(3,1,1))
        q=np.array([[.1,.1,2.]])
        uv=np.column_stack([project(q,x,r)[0] for x,r in zip(X,R)])
        self.assertTrue(recheck(q,np.array([[0,1,2]]),uv,X,R)[0][0])
        uv[0,0]+=8
        self.assertFalse(recheck(q,np.array([[0,1,2]]),uv,X,R)[0][0])

    def test_agreement(self):
        P=np.zeros((2,3,3))
        P[1,:,0]=[.01,.09,.03]
        idx,_=agree(P,np.zeros((2,3)),np.ones((2,3),bool),np.array([[1,5,.5]]*2))
        self.assertEqual(idx.tolist(),[0])

    def test_paired_stop(self):
        a=np.r_[np.zeros(21),1.,1.]
        d=compare(a,np.r_[np.zeros(22),1.],np.arange(23))
        self.assertEqual(d['all']['reason'],'below_threshold')
        self.assertEqual(d['sections']['0']['gained'],1)

    def test_dedup(self):
        ix=unique_samples(np.array([[1],[1],[2]]),np.zeros((3,6)),np.array([.01,.004,.03]))
        self.assertEqual(ix.tolist(),[1,2])

    @unittest.skipUnless(find_spec('scipy'),'surface dependencies')
    def test_gap(self):
        uv=np.array([[x,y] for x in [10,15,20,100,105,110] for y in [10,15,20]])
        xyz=np.column_stack((uv*.005,np.ones(len(uv))))
        f=triangles(xyz,np.zeros((18,3),int),uv,np.zeros((1,3)))
        self.assertGreater(len(f),0)
        self.assertTrue(np.all(np.ptp(uv[f,0],axis=1)<=17))

    @unittest.skipUnless(find_spec('scipy'),'surface dependencies')
    def test_search(self):
        X=np.array([[0.,0,0],[.25,0,0],[-.25,0,0]])
        pairs=propose(X,np.tile(np.eye(3),(3,1,1)),np.array([1,1,2]),np.ones(3,bool))
        self.assertEqual(pairs,[(0,2),(1,2)])

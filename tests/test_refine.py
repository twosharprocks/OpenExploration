from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from importlib.util import find_spec as module_spec
import numpy as np

from caveflow.refine import assess, assemble, expand, edge_check
from caveflow.refine_evidence import topology


class RefineTests(unittest.TestCase):
    def setUp(self):
        v=np.array([[0,0,0],[1,0,0],[0,1,0],[1,1,0],[2,0,0],[2,1,0]],float)
        self.tri=np.array([[0,1,2],[2,1,3],[3,1,4],[3,4,5]])
        self.src=v,np.zeros_like(v,dtype=np.uint8),self.tri
        self.old=v[:3].copy(),self.src[1][:3].copy(),self.tri[:1].copy()
        self.keep=np.array([True,False,False,False])

    @unittest.skipUnless(module_spec("scipy"), "Requires the surfaces extra")
    def test_previously_moved_vertices_and_old_additions(self):
        self.old[0][0,2]=.25
        mapping,taken,moved=topology(self.src,self.old,self.keep)
        self.assertEqual(np.flatnonzero(moved).tolist(),[0])
        enlarged,_=expand(self.src,self.old,mapping,[1])
        self.assertEqual(enlarged[0][0,2],.25)
        self.assertEqual(len(enlarged[0]),4)
        self.assertEqual(topology(self.src,enlarged,self.keep)[1].tolist(),[True,True,False,False])

    @unittest.skipUnless(module_spec("scipy"), "Requires the surfaces extra")
    def test_changed_colours_and_reordered_faces_rejected(self):
        self.old[1][0,1]=255
        with self.assertRaises(ValueError):
            topology(self.src,self.old,self.keep)
        self.old[1][0,1]=0
        self.old[2][0]=[0,2,1]
        with self.assertRaises(ValueError):
            topology(self.src,self.old,self.keep)

    def test_shared_edge_and_nonmanifold(self):
        self.assertEqual(edge_check(self.tri[:1],self.tri[1:2]),1)
        with self.assertRaises(ValueError):
            edge_check(self.tri[:2],np.array([[1,2,4]]))
        with self.assertRaises(ValueError):
            edge_check(self.tri[:1],self.tri[-1:])

    @unittest.skipUnless(module_spec("scipy"), "Requires the surfaces extra")
    def test_stopped_section_and_existing_faces_excluded(self):
        # Two connected candidates touch the old rim, one at each end.
        keep=np.array([True,False,False,True])
        data=dict(ids=np.arange(4),labels=np.array(['s0']*4),ok=np.ones(4,bool),area=np.ones(4))
        groups=assemble(self.src,self.src,None,keep,data,['s0'])
        self.assertEqual(groups['s0'].tolist(),[1,2])
        self.assertEqual(assemble(self.src,self.src,None,keep,data,['s1']),{})
        self.assertEqual(assemble(self.src,self.src,None,np.ones(4,bool),data,['s0']),{})

    def test_threshold_and_cross_section_attribution(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)
            labels=np.repeat(['s0','s1','s2','s3'],22)
            test=np.ones(88,bool)
            initial=np.tile(np.r_[np.zeros(20),1.,1.],4)
            np.savez(p/'check.npz',reverse=initial,bad=[False,True,False])
            for k,idx in [('s0',[20,42]),('s1',[43]),('s2',[64])]:
                (p/(k+'.ply')).write_bytes(b'fixture')
                dist=np.ones(88)
                dist[idx]=.01
                np.savez(p/(k+'.npz'),forward=np.full(20000,.02),reverse=dist)
            test[64]=False
            accepted,outcomes,_,after=assess(p,dict(s0=[0],s1=[1],s2=[2]),
                ['s0','s1','s2','s3'],labels,test,5.)
            self.assertEqual(accepted,['s0'])
            self.assertTrue(outcomes['s0']['continue_refinement'])
            self.assertEqual(outcomes['s1']['gained'],0)
            self.assertEqual(outcomes['s2']['reason'],'fit_rejected')
            self.assertEqual(outcomes['s3']['reason'],'no_attached_patch')
            self.assertEqual(np.flatnonzero(after<initial).tolist(),[20,42])

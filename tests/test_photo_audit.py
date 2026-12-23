import unittest
from importlib.util import find_spec as module_spec
import numpy as np
from caveflow.split_stereo import folds,validate_groups
from caveflow.photo_checks import paired_points, sample, evaluate, agreement
from caveflow.photo_local import blocks, components, close_to_patch


class PhotographAuditTests(unittest.TestCase):
    @unittest.skipUnless(module_spec("scipy"), "Requires the surfaces extra")
    def test_components_require_shared_edges(self):
        labels=components(np.array([[0,1,2],[0,2,3],[3,4,5]]))
        self.assertEqual(labels[0],labels[1])
        self.assertNotEqual(labels[2],labels[0])

    def test_closed_triangle_distance(self):
        tri=np.array([[[0.,0.,0.],[1.,0.,0.],[0.,1.,0.]]])
        p=np.array([[.1,.1,.05],[.1,.1,.11],[.5,.55,0.],[.8,.8,0.],[-.07,-.07,0.]])
        self.assertEqual(close_to_patch(p,tri).tolist(),[True,False,True,False,True])

    def test_frozen_cells_and_displaced_controls(self):
        pts=np.array([[0,0,0]]*8+[[1,1,1]]*7)
        dist=np.full((3,15),.15)
        dist[0]=.02
        row=blocks(pts,np.array(['s0']*15),dist)['s0']
        self.assertEqual(row,dict(eligible=1,match=1,distinct=1,shifted_pass=0))

    def test_reproducible_disjoint_folds(self):
        first=folds({2:['y','x'],1:['a','b']})
        self.assertEqual(first,folds({1:['b','a'],2:['x','y']}))
        self.assertEqual(first['a'],'A')
        self.assertEqual(first['x'],'B')
        with self.assertRaises(ValueError):
            folds({1:['a'],2:['a']})

    def test_duplicate_image_under_different_name(self):
        names=list('abcdefghij')
        groups={'s0':{'A':names[:5],'B':names[5:]}}
        photo=dict(zip(names,range(10)))
        self.assertEqual(validate_groups(groups,photo)['A'],names[:5])
        photo['a']=photo['g']
        with self.assertRaises(ValueError):
            validate_groups(groups,photo)

    def test_no_cherry_picking_sparse_regions(self):
        dist=np.zeros((2,100))
        dist[1,-20:]=.20
        result=agreement(dist)
        self.assertFalse(result['passes'])
        self.assertAlmostEqual(result['within_10cm'],.8)
        with self.assertRaises(ValueError):
            agreement(np.array([[np.nan],[0]]))

    def test_displaced_controls_and_gains(self):
        shape=np.full((2,50),.015)
        other=np.full((2,2,50),.15)
        a=np.array([[.09,.17],[.18,.22]])
        b=np.array([[.08,.09],[.09,.05]])
        result=evaluate(shape,other,a,b,.0)
        self.assertEqual(result['status'],'supported')
        self.assertEqual(result['paired_gain'],1)
        self.assertEqual(evaluate(shape,other,a,b,.25)['status'],'depth_conflict')
        self.assertEqual(evaluate(shape,other,b,b,.0)['status'],'no_confirmed_gain')
        other[0]=shape
        self.assertEqual(evaluate(shape,other,a,b,.0)['status'],'ambiguous')

    @unittest.skipUnless(module_spec("scipy"), "Requires the surfaces extra")
    def test_normals_duplicates_and_range(self):
        a=np.array([[0,0,0],[.01,0,0],[1,0,0],[2,0,0]])
        b=a.copy()
        b[-1,2]=.1
        n=np.tile([0.,0.,1.],(4,1))
        m=n.copy()
        m[2]*=-1
        i,j=paired_points(a,b,n,m)
        self.assertEqual(len(i),1)
        self.assertEqual(i[0],j[0])

    def test_area_sampling(self):
        x=np.array([[0.,0.,0.],[0.,1.,0.],[2.,0.,0.]])
        p,n=sample(x,np.array([[0,1,2]]),128)
        self.assertEqual(len(p),128)
        self.assertTrue(np.all(n[:,2]==-1))
        self.assertTrue(np.all(p[:,0]/2+p[:,1]<=1.000001))
        with self.assertRaises(ValueError):
            sample(x,np.array([[1,1,1]]))

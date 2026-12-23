import unittest
from importlib.util import find_spec

import numpy as np
from caveflow.revisit import root, unique_matches, check_pose
from caveflow.revisit_check import intersect, check_cells


class Correspondences(unittest.TestCase):
    def test_root(self):
        np.testing.assert_allclose(root([[.25,.25],[0,0]])**2, [[.5,.5],[0,0]])
        with self.assertRaises(ValueError):
            root([[-1,1]])

    def test_ratio_and_uniqueness(self):
        q,r=unique_matches(np.array([[3,2],[3,5],[2,3],[1,1],[-1,4],[6,8]]),
                           np.array([[.1,1],[.12,2],[.7,1],[0,1],[0,1],[0,0]]),ratio=.8)
        self.assertEqual(list(q),[1])
        self.assertEqual(list(r),[3])

    def test_intersection(self):
        x=np.zeros(3)
        y=np.array([.2,0,0])
        a=np.array([0.,0,1])
        b=np.array([-.2,0,2])
        b/=np.linalg.norm(b)
        np.testing.assert_allclose(intersect(x,y,a,b),[0,0,2],atol=1e-9)
        self.assertIsNone(intersect(x,y,a,a))
        self.assertIsNone(intersect(x,y,-a,-b))
        self.assertIsNone(intersect(x,y+[0,.1,0],a,b))


@unittest.skipUnless(find_spec('cv2'), 'Requires the features extra')
class Holdout(unittest.TestCase):
    def setUp(self):
        self.xyz=np.random.default_rng(19).uniform([-1,-1,2],[1,1,4],size=(32,3))
        self.params={}
        self.views={}
        for camera,x in [('a',-.2),('b',.2)]:
            xyz=self.xyz-[x,0,0]
            self.params[camera]=[1200,1200,1392,1218]+[0]*8
            self.views[camera]=(np.arange(len(xyz)),1200*xyz[:,:2]/xyz[:,2:]+[1392,1218])

    def test_recovered_and_shifted(self):
        rows=check_cells(self.xyz,self.views,self.params)
        self.assertEqual(len(rows),32)
        self.assertLess(max(row['error_m'] for row in rows),1e-4)
        # Moving only the test observation in both pictures must show up as error.
        for _,uv in self.views.values():
            uv[0,0]+=120/self.xyz[0,2]
        rows=check_cells(self.xyz,self.views,self.params)
        self.assertAlmostEqual(next(row['error_m'] for row in rows if row['index']==0),.1,places=4)

    def test_shared_cell_has_no_independent_support(self):
        rows=check_cells(self.xyz+[2,2,0],self.views,self.params,cell=10)
        self.assertEqual(len(rows),32)
        self.assertTrue(all(row['error_m'] is None for row in rows))
        pose=check_pose(self.xyz*.01+[.02,.02,0],self.views['a'][1],self.params['a'])
        self.assertFalse(pose['candidate'])

    def test_duplicate_and_fractional_track(self):
        for bad in ([1,1],[1.1,2.1]):
            with self.assertRaises(ValueError):
                check_cells(self.xyz,{'a':(bad,[[0,0],[1,1]])},self.params)

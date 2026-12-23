import unittest
from importlib.util import find_spec as module_spec
import numpy as np

from caveflow.neighbour_search import closest, face_graph, Neighbourhood
from caveflow.neighbour_fit import assess, pinned_taper, quality, ray_control


def plane(n=31):
    a,b = np.indices((n,n))
    v = np.c_[a.ravel(), b.ravel(), np.zeros(n*n)]*.04
    ids = (a*n+b)[:-1,:-1].ravel()
    f = np.vstack([ids[:,None]+k for k in ([0,n,n+1],[0,n+1,1])])
    return v,f


class NeighbourTest(unittest.TestCase):
    def test_closest(self):
        tri = np.array([[[0.,0.,0.],[1.,0.,0.],[0.,1.,0.]]])
        for q,want in [([.2,.2,.1],[.2,.2,0]),([1,1,0],[.5,.5,0]),([-1,-1,0],[0,0,0])]:
            _,x,d = closest(np.array(q),tri)
            np.testing.assert_allclose(x,want)
            self.assertAlmostEqual(d,np.linalg.norm(np.subtract(q,want)))

    @unittest.skipUnless(module_spec("scipy"), "Requires the surfaces extra")
    def test_point_touch_and_nonmanifold_edges(self):
        v = np.array([[0.,0.,0.],[1,0,0],[0,1,0],[0,-1,0],[0,0,1],[-1,0,0],[0,0,-1]])
        f = np.array([[0,1,2],[0,1,3],[0,1,4],[0,5,6]])
        self.assertEqual(face_graph(f,v[f]).nnz,0)
        self.assertEqual(face_graph(f[:2],v[f[:2]]).nnz,1)

    @unittest.skipUnless(module_spec("scipy"), "Requires the surfaces extra")
    def test_two_adjacent_sheets(self):
        v,f = plane()
        faces = np.vstack([f,f+len(v)])
        verts = np.vstack([v,v+[0,0,.025]])
        anchors = np.array([[.44,.4,0],[.68,.4,0]])
        mesh = Neighbourhood(verts,faces,anchors,.8)
        self.assertTrue(mesh.connected)
        self.assertFalse(mesh.inspect(np.array([.5,.4,0]))['eligible'])
        self.assertFalse(mesh.inspect(np.array([.5,.6,.024]))['eligible'])
        self.assertTrue(mesh.inspect(np.array([.5,.6,.002]))['eligible'])
        wt = pinned_taper(verts,faces,mesh,np.vstack([anchors,[.56,.76,0]]),.006)
        self.assertTrue(np.all(wt[len(v):]==0))
        # The second sheet is a fixed surface only 25 mm away, so taper near it.
        self.assertGreater(wt.max(),0)
        self.assertLess(wt.max(),.1)
        single = Neighbourhood(v,f,anchors,.8)
        free = pinned_taper(v,f,single,np.vstack([anchors,[.56,.76,0]]),.006)
        self.assertGreater(free.max(),.9)
        for node,_,_ in mesh.snaps:
            self.assertTrue(np.all(wt[faces[mesh.ids[node]]]==0))
        self.assertTrue(quality(verts,verts+wt[:,None]*[0,0,.006],faces)['passes'])

    def test_nonregression_and_unsupported_rays(self):
        self.assertFalse(assess([2,2,3],[1,1,5])['passes'])
        self.assertFalse(assess([2,3],[1,1])['passes'])
        self.assertTrue(assess([2,2,3],[1,1,2])['passes'])
        self.assertIsNone(ray_control(np.ones(3),[]))

    def test_guard_against_fold(self):
        v,f = plane()
        x = v.copy()
        x[0] = [.08,.08,0]
        self.assertFalse(quality(v,x,f)['passes'])

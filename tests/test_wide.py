import unittest
from importlib.util import find_spec as module_spec

import numpy as np
from caveflow.wide_search import consensus, peak, project, warp
from caveflow.wide_corridor import corridor, offsets
from caveflow.wide_verify import predict, result


class WideViews(unittest.TestCase):
    def test_plane_and_pixel_geometry(self):
        x = np.array([.1,.3,2.])
        origin = np.zeros(3)
        target = np.array([.5,0.,0.])
        a = np.diag([500.,500.,1.])
        b = np.diag([600.,600.,1.])
        np.testing.assert_allclose(warp(x,origin,a,origin,a),np.eye(2),atol=1e-9)
        j = offsets(x,origin,a,target,b,np.array([0.,0.,1.]))
        np.testing.assert_allclose(j,1.2*np.eye(2))
        self.assertIsNone(offsets(np.array([0.,0.,2.]),origin,a,target,b,np.array([1.,0.,0.])))

    def test_peak_and_corridor(self):
        yy,xx = np.mgrid[:23,:23]
        z = 1.-((xx-7.2)**2+(yy-9.3)**2)*.01
        xy,score,margin = peak(z)
        np.testing.assert_allclose(xy,[7.2,9.3])
        self.assertGreater(margin,.05)
        z[20,20] = score
        self.assertEqual(peak(z)[2],0.)
        z[0,0] = 2.
        self.assertIsNone(peak(z))
        gate = corridor(np.array([0.,0.]),np.array([[-3.,0.],[3.,0.]]),6,1.)
        self.assertTrue(gate[6,9])
        self.assertFalse(gate[6,11])
        self.assertFalse(gate[8,6])

    def test_distinct_support(self):
        def vote(x,side):
            return dict(uv=[x,10.],side=side,score=.8)
        self.assertIsNone(consensus([vote(10,'A'),vote(11,'A')]))
        self.assertIsNone(consensus([vote(10,'A'),vote(18,'B')]))
        v = consensus([vote(10,'A'),vote(11,'B'),vote(44,'B')])
        self.assertEqual(v['votes'],2)
        self.assertEqual(v['uv'],[10.5,10.])

    @unittest.skipUnless(module_spec("scipy"), "Requires the surfaces extra")
    def test_reserved_pixels_cannot_move_fit(self):
        p = np.diag([500.,500.,1.])
        target = np.array([.02,.04,2.])
        def view(dx,shift=0.):
            c = np.array([dx,0.,0.])
            return c,p,project(target,c,p)+np.array([shift,0.])
        sources = [view(-.1,.5),view(.1,-.5)]
        extra = [view(.55),view(-.55),view(.65)]
        check = [view(-.8),view(.8)]
        r = predict(target,sources,extra,check)
        s = predict(target,sources,extra,[view(-.8,20.),view(.8,20.)])
        np.testing.assert_allclose(r['proposal'],s['proposal'])
        self.assertLess(r['after_rms'],r['before_rms'])
        self.assertEqual(len(r['loo_px']),3)
        opts = dict(training=3,reserve=2,angle_fit=15.,angle_test=20.,split_cm=1.)
        self.assertEqual(result(dict(r,**opts)),'supported')
        self.assertEqual(result(dict(s,**opts)),'reserve_conflict')
        self.assertEqual(result(dict(r,**opts) | dict(split_cm=7.)),'split_conflict')
        self.assertEqual(result(dict(r,**opts) | dict(reserve=1)),'insufficient_views')
        self.assertEqual(result(dict(r,**opts) | dict(loo_px=[.4,.4,6.])),'unstable_fit')

import unittest
import numpy as np
from caveflow.view_gain import overlap


class TestViewGain(unittest.TestCase):
    def test_paired_union(self):
        a=np.array([.1,.01,.2,.3])
        b=np.array([.3,.01,.1,.2])
        r=overlap(a,b)
        self.assertEqual([r[k] for k in ('primary','alternate','both','union','additional')],
                         [2,2,1,3,1])
        self.assertEqual(r['improvement_pct'],50.)

    def test_threshold(self):
        a=np.r_[np.zeros(20),.5]
        b=np.zeros(21)
        self.assertTrue(overlap(a,b)['meets_threshold'])
        self.assertFalse(overlap(a,b,5.1)['meets_threshold'])
        self.assertFalse(overlap(a,a)['meets_threshold'])
        self.assertIsNone(overlap(np.ones(21),b)['improvement_pct'])

    def test_reject_invalid(self):
        for x in ([0],[0,-.2],[np.nan,.4],[np.inf,.3]):
            with self.assertRaises(ValueError):
                overlap([0,.1],x)

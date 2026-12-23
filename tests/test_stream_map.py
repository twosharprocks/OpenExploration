import unittest
import numpy as np
from caveflow.stream_check import link,reachable
from caveflow.stream_map import plan


class StreamTests(unittest.TestCase):
    def spec(self):
        return dict(anchor='A',streams={c:{c+str(i):dict(sha=c+str(i),center=[i,0,0])
            for i in range(3)} for c in 'ABC'},links=[['B','A'],['C','B']],window=1,neighbours=1)

    def test_no_shortcut(self):
        pairs=plan(self.spec())
        self.assertEqual(len(pairs),10)
        self.assertFalse(any(a[0]=='A' or {a[0],b[0]}=={'A','C'} for a,b in pairs))
        self.assertIn(('C1','B1'),pairs)
        self.assertNotIn(('C1','B2'),pairs)

    def test_aliases(self):
        s=self.spec()
        s['streams']['B']['B1']['sha']='C0'
        with self.assertRaises(ValueError):
            plan(s)
        s=self.spec()
        s['links'].append(['A','B'])
        with self.assertRaises(ValueError):
            plan(s)

    def test_insufficient_spread(self):
        x=np.zeros((12,4))
        x[:,3]=.01
        self.assertFalse(link(x)['passed'])
        x[:,0]=np.arange(12)*.1
        self.assertTrue(link(x)['passed'])
        self.assertFalse(link(x[:11])['passed'])
        x[:4,3]=.30
        self.assertFalse(link(x)['passed'])

    def test_reachable(self):
        self.assertEqual(reachable('A',[('C','B'),('A','B'),('D','E')]),list('ABC'))
        self.assertEqual(reachable('A',[]),['A'])

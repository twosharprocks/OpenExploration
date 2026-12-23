import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import numpy as np
from caveflow.sections import divide
from caveflow.section_check import intersect,connected
from caveflow.whole import voxel,DT,surface
from caveflow.__main__ import sha,write


class Whole(unittest.TestCase):
    def test_empty_mesher_preserves_input(self):
        def empty(exe,log,reserve,op,**kw):
            kw['output_path'].write_bytes(b'ply\nelement vertex 0\nelement face 0\nend_header\n')
        with TemporaryDirectory() as d, patch('caveflow.whole.command',empty):
            src=Path(d)
            cloud=src/'merged.ply'
            cloud.write_bytes(b'example')
            write(src/'merge.json',dict(cloud=sha(cloud)))
            with self.assertRaisesRegex(ValueError,'Empty Poisson surface'):
                surface(src,src/'output','colmap',50,10,7,.06,.15,4)
            self.assertEqual(cloud.read_bytes(),b'example')
            self.assertFalse((src/'output/surface.json').exists())

    def test_owners(self):
        pos={str(i):[i,0,0] for i in range(16)}
        obs={k:set(range(int(k),int(k)+9)) for k in pos}
        groups=divide(pos,obs,4,2,2)
        self.assertEqual(sorted(pos),sorted(k for g in groups for k in g['core']))
        for g in groups:
            self.assertEqual(2,len(g['overlap']))
            self.assertFalse(set(g['core']) & set(g['overlap']))
        self.assertEqual(groups,divide(pos,obs,4,2,2))

    def test_sparse(self):
        o=[[1.,0,0],[-1.,0,0]]
        v=[[-1.,0,2],[1.,0,2]]
        np.testing.assert_allclose(intersect(o,v),[0,0,2])
        self.assertIsNone(intersect(o,[[0.,0,1],[0.,0,1]]))
        self.assertIsNone(intersect(o,np.negative(v)))
        self.assertIsNone(intersect(o,[[-1.,0,2],[1.,1,2]]))

    def test_fail_closed(self):
        self.assertTrue(connected(['a','b','c'],[('b','c'),('a','b')]))
        self.assertFalse(connected(['a','b','c'],[('a','b')]))

    def test_voxel(self):
        data=np.zeros(3,dtype=DT)
        data['xyz'][:,0]=[.02,.005,-.001]
        data['rgb'][:,0]=[1,2,3]
        a=voxel(data,.04)
        self.assertEqual([3,1],a['rgb'][:,0].tolist())
        np.testing.assert_array_equal(a,voxel(data[::-1],.04))
        with self.assertRaises(ValueError):
            voxel(data,0)

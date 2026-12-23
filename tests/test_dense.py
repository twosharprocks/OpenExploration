"""Exercise the dense pilot's safeguards without a GPU or any external data."""
from pathlib import Path
import struct
import tempfile
import unittest
import numpy as np
from caveflow.model import read_ply
from caveflow.selection import neighbours, views
from caveflow.dense import plan


class DenseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def test_integer_face_count(self):
        p = self.root/"mesh.ply"
        header = ("ply\nformat binary_little_endian 1.0\nelement vertex 3\n"
                  "property float x\nproperty float y\nproperty float z\n"
                  "property float value\nelement face 1\nproperty list int int vertex_indices\n"
                  "end_header\n").encode()
        vertices = struct.pack("<12f",0,0,0,9,1,0,0,8,0,1,0,7)
        p.write_bytes(header+vertices+struct.pack("<4i",3,0,1,2))
        a,b,c = read_ply(p)
        np.testing.assert_array_equal(c,[[0,1,2]])
        self.assertIsNone(b)
        p.write_bytes(header+vertices+struct.pack("<4i",4,0,1,2))
        with self.assertRaises(ValueError):
            read_ply(p)

    def test_binary_views_and_selection(self):
        path = self.root/"images.bin"
        with path.open("wb") as f:
            f.write(struct.pack("<Q",4))
            for i,(n,pts) in enumerate([("a",[1,2,-1]),("b",[1,2,3]),("c",[3]),("d",[5,-1])]):
                f.write(struct.pack("<I7dI",i+1,1,0,0,0,0,0,0,1))
                f.write(n.encode()+bytes(1)+struct.pack("<Q",len(pts)))
                for pt in pts:
                    f.write(struct.pack("<ddq",0.,0.,pt))
        data=views(self.root)
        self.assertEqual(neighbours(data,"a",3),["a","b","c"])
        with self.assertRaises(ValueError):
            neighbours(data,"a",4)
        path.write_bytes(path.read_bytes()[:-2])
        with self.assertRaises(ValueError):
            views(self.root)

    def test_preflight(self):
        images=["1","2","3","4","5"]
        for name in images:
            (self.root/name).write_bytes(b"example")
        budget=plan(self.root,set(images),images,[960],2,5*2**30)
        self.assertGreater(budget,5*960**2*16)
        for names,edges,free in [(images,[960],2*2**30),(images,[960,960],10**10),
                                 (images+["2"],[960],10**10),(images+["../x"],[960],10**10)]:
            with self.assertRaises(ValueError):
                plan(self.root,set(names),names,edges,2,free)

"""Small binary fixtures for the fixed-pose validation stage."""
from pathlib import Path
import struct
import tempfile
import unittest
import numpy as np

from caveflow.holdout import select, camera
from caveflow.support import project, depth_map, intrinsics, evidence, independent, check_frame


def pose(x):
    return (1., 0., 0., 0., -x, 0., 0.)


class HoldoutTests(unittest.TestCase):
    def test_selection(self):
        data = {str(i): (pose(i), set(range(10))) for i in reversed(range(12))}
        data["isolated"] = (pose(4), set(range(20, 31)))
        data["0"][1].update(range(20, 31))
        result = select(data, ["0"], ["0", "4"], 5, 2, 8)
        self.assertEqual(list(result), ["2", "3", "5", "6", "7"])
        self.assertTrue(all(item["neighbours"] == 4 for item in result.values()))
        with self.assertRaises(ValueError):
            select(data, ["0"], ["0"], 5, 3, 7)
        with self.assertRaises(ValueError):
            select(data, ["0"], ["1"], 5, 2)

    def test_projection(self):
        xyz = np.array([[0,0,2], [1,0,2], [0,1,2], [0,0,-2], [-1,0,2]])
        uv, z, residual = project(xyz, pose(0), (2,2,2,2,.5,.5), np.array([[2.,1.],[0,1]]))
        np.testing.assert_allclose(uv[0], [.5,.5])
        np.testing.assert_allclose(residual, [0,-1,np.nan,np.nan,np.nan])
        self.assertEqual(z[-2], -2)
        np.testing.assert_allclose(camera(pose(4))[1], [4,0,0])
        with self.assertRaises(ValueError):
            camera([0]*7)

    def test_depth_and_calibration(self):
        with tempfile.TemporaryDirectory() as root:
            d = Path(root)/"depth"
            d.write_bytes(b"2&1&1&"+struct.pack("<ff",1,2))
            np.testing.assert_equal(depth_map(d,2,1), [[1,2]])
            with self.assertRaises(ValueError):
                depth_map(d,1,2)
            c = Path(root)/"camera"
            c.write_bytes(struct.pack("<QIIQQ4d",1,7,1,2,1,1.,1.,1.,.5))
            self.assertEqual(intrinsics(c)[7][:2], (2,1))
            c.write_bytes(c.read_bytes()[:-1]+b"00")
            with self.assertRaises(ValueError):
                intrinsics(c)

    def test_parallax_and_missing(self):
        points = np.array([[0.,0.,1.]]*4)
        centres = np.array([[0.,0.,0.],[.01,0.,0.],[.02,0.,0.],[.3,0.,0.]])
        errors = np.array([[0.,0.,0.,0.], [.01,0.,0.,np.nan], [np.nan,0.,-.3,0.], [0.,1.,-.4,np.nan]])
        out = evidence(points,centres,errors,.02)
        np.testing.assert_equal(out["supported"], [True,False,False,False])
        np.testing.assert_equal(out["nearer"], [0,0,2,0])
        np.testing.assert_equal(out["farther"], [0,1,0,0])
        np.testing.assert_equal(out["valid"], [3,4,4,2])

    def test_registration_and_duplicates(self):
        original = {"a":(pose(1),set()),"b":(pose(2),set())}
        check_frame(original, {"a":original["a"]}, {"a":"x"}, ["a"])
        with self.assertRaises(ValueError):
            check_frame(original, {"a":original["b"]}, {"a":"x"}, ["a"])
        with self.assertRaises(ValueError):
            check_frame(original, {"a":original["a"]}, {"a":"x"}, ["a","missing"])
        for group in ({"b":"x"}, {"a":"y"}, {"b":"y","c":"y"}):
            with self.assertRaises(ValueError):
                independent({"a":"x"}, group, ["a"])

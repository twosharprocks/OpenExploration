import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
import numpy as np

from caveflow import complement, paired, surface_guard
from caveflow.__main__ import sha


class ComplementTests(unittest.TestCase):
    def test_diversity_and_stop(self):
        centres = {'a': [0., 0., 0.], 'b': [.01, 0., 0.],
                   'side': [1., 0., 0.], 'repeat': [.05, 0., 0.], 'weak': [1., 2., 0.]}
        pts = {1: np.array([0., 0., 2.]), 2: np.array([0., .1, 2.])}
        tracks = {k: {1, 2} for k in centres}
        tracks['weak'] = {1}
        names, log = complement.extend(centres, tracks, pts, ['a', 'b'], 3, minimum=2)
        self.assertEqual(names, ['a', 'b', 'side'])
        self.assertEqual(log[0]['new_angles'], 2)
        with self.assertRaises(ValueError):
            complement.extend(centres, tracks, pts, ['a', 'a'], 2)


class PairedTests(unittest.TestCase):
    def test_loss_visible_after_net_gain(self):
        pts = np.eye(3)
        initial = pts, np.array([.03, .2, .3]), np.array([.04, .07])
        modified = pts, np.array([.3, .05, .04]), np.array([.01, .02])
        result = paired.compare(initial, modified, .1)
        self.assertEqual((result['lost'], result['gained']), (1, 2))
        self.assertEqual(result['retained_fraction'], 0.)
        self.assertEqual(paired.compare(modified, initial, .1)['status'], 'REVIEW')
        with self.assertRaises(ValueError):
            paired.compare(initial, (pts[::-1], *modified[1:]), .1)

    def test_no_prior_coverage(self):
        pts = np.eye(3)
        a = pts, np.ones(3), np.ones(3)
        b = pts, np.zeros(3), np.zeros(3)
        self.assertEqual(paired.compare(a, b, .2)['status'], 'IMPROVED')
        self.assertIsNone(paired.compare(a, b, .2)['retained_fraction'])
        with self.assertRaises(ValueError):
            paired.compare(a, (pts, np.zeros(3), np.array([np.nan])), .1)


@unittest.skipUnless(importlib.util.find_spec('scipy'), 'optional surfaces extra')
class GuardTests(unittest.TestCase):
    def test_unmeasured_middle_and_edge_limit(self):
        xyz = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [4., 0., 0.]])
        f = np.array([[0, 1, 2], [1, 3, 2]])
        cloud = np.vstack((xyz, [.5, 0, 0], [0, .5, 0], [.5, .5, 0], [1/3, 1/3, 0]))
        metrics = surface_guard.measure(xyz, f, cloud, .1)
        np.testing.assert_equal(surface_guard.screen(*metrics, .02, .5), [True, False])
        self.assertAlmostEqual(metrics[2][0], .005)
        with self.assertRaises(ValueError):
            surface_guard.screen(*metrics, .3, .05)
        with self.assertRaises(ValueError):
            surface_guard.measure(xyz, f, cloud, 0.)

    def test_roundtrip_and_hash_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run = root/'trial'
            path = run/'960'
            path.mkdir(parents=True)
            xyz = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [9., 0., 0.]])
            rgb = np.arange(12, dtype=np.uint8).reshape(-1, 3)
            surface_guard.save_mesh(path/'mesh.ply', xyz, rgb, np.array([[0,1,2],[1,3,2]]))
            cloud = path/'fused.ply'
            cloud.write_bytes(b'ply\nformat ascii 1.0\nelement vertex 4\nproperty float x\nproperty float y\nproperty float z\nend_header\n0 0 0\n1 0 0\n0 1 0\n9 0 0\n')
            manifest = {'outputs': {'960': {'cloud': sha(cloud), 'mesh': sha(path/'mesh.ply')}}}
            (run/'run.json').write_text(json.dumps(manifest))
            result = surface_guard.run(run, 960, root/'test', .1, .08, .2)
            self.assertEqual(result['retained'], 1)
            with self.assertRaises(ValueError):
                surface_guard.run(run, 960, root/'test', .1, .08, .2)
            with self.assertRaises(ValueError):
                surface_guard.run(run, 960, run/'test', .1, .08, .2)
            with cloud.open('ab') as f:
                f.write(b' ')
            with self.assertRaises(ValueError):
                surface_guard.run(run, 960, root/'again', .1, .08, .2)

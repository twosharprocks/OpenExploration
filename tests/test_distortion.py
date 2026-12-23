import unittest
from importlib.util import find_spec as module_spec
import numpy as np

from caveflow.distortion import (displaced_normals, field, local_axes, material_points,
                                 deformation)
from caveflow.distortion_tracks import errors, link
from caveflow.distortion_report import counts


class KnownDeformation(unittest.TestCase):
    def test_locked_sampling(self):
        rng = np.random.default_rng(361)
        rng.choice(1, 12, p=[1.])
        w = rng.dirichlet(np.ones(3), 12)
        v = np.eye(3)
        f = np.array([[0, 1, 2]])
        group = np.array([0])
        xyz = w[None]
        idx, weights = material_points(v, f, group, xyz)
        np.testing.assert_allclose(weights, xyz)
        np.testing.assert_array_equal(idx[0, 3], f[0])
        with self.assertRaises(ValueError):
            material_points(v, f, group, xyz+.0001)

    def test_rigid_and_local_motion(self):
        n = np.array([[[0., 0., 1.], [0., 0., -1.]]])
        normal, tangent = local_axes(n)
        self.assertAlmostEqual(abs(normal[0, 2]), 1.)
        self.assertAlmostEqual(np.linalg.norm(tangent), 1.)
        self.assertAlmostEqual(np.sum(normal*tangent), 0.)
        z = dict(normals=n, xyz=np.zeros_like(n))
        for i, mode in enumerate(('east', 'north', 'up')):
            move, change, _ = deformation(None, None, z, None, None, mode)
            np.testing.assert_allclose(move[0, 1], np.eye(3)[i])
            self.assertIsNone(change)

    def test_bow_and_scale(self):
        v = np.array([[i, j, 0.] for i in (-2, 0, 2) for j in (-1, 1)])
        bow, _ = field(v, 'bend')
        np.testing.assert_allclose(np.linalg.norm(bow, axis=1), [0,0,1,1,0,0], atol=1e-12)
        f = np.array([[[0, 1, 2]]])
        a = displaced_normals(v[f], bow[f], .1)
        b = displaced_normals(v[f], bow[f], -.1)
        self.assertAlmostEqual(np.linalg.norm(a), 1.)
        self.assertGreater(abs(a[0,0,0]), .01)
        self.assertAlmostEqual(a[0,0,0], -b[0,0,0])
        delta, radius = field(v+7, 'scale')
        np.testing.assert_allclose(delta, v/np.sqrt(5))
        self.assertAlmostEqual(radius, np.sqrt(5))
        with self.assertRaises(ValueError):
            field(v*0, 'scale')

    @unittest.skipUnless(module_spec("scipy"), "Requires the surfaces extra")
    def test_links_use_a_and_require_three_cells(self):
        xyz = np.array([[[.01,0,0], [.11,0,0], [.21,0,0]]])
        pairs = np.zeros((5,12))
        pairs[:, 6] = [.01, .11, .21, .22, .50]
        pairs[:, 9] = [.01, .11, 20., .22, .21]
        ids, index = link(xyz, pairs)
        np.testing.assert_array_equal(ids, [0,1,2])
        shift = np.zeros_like(xyz)
        shift[:, :, 1] = .10
        np.testing.assert_allclose(errors(pairs[ids], index, 1, 3, shift), [.10])
        self.assertTrue(np.isnan(errors(pairs[:2], index[:2], 1, 3)[0]))

    def test_count_fallback_and_preexisting_alerts(self):
        hold = np.array([[True, False, True, True]])
        alert = np.array([[False, True, True, True]])
        keep = np.array([True, True, True, False])
        row = counts(hold, alert, keep, np.array([np.nan,.02,.09,.01]))
        self.assertEqual(row, dict(tests=3, surface=2, paired_tests=2, paired_surface=1,
                                   paired_combined=2, linked_tests=1, linked_surface=0,
                                   linked_combined=1))

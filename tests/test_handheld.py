import importlib.util
import unittest
import numpy as np


@unittest.skipUnless(importlib.util.find_spec("scipy"), "requires raven extras")
class Handheld(unittest.TestCase):
    def test_arbitrary_yaw_and_outliers(self):
        from caveflow.handheld import solve_levelled
        rng = np.random.default_rng(56)
        q = rng.normal(size=(35, 3))
        q /= np.linalg.norm(q, axis=1)[:, None]
        centre = [-2., 3., .2]
        xyz = centre + (q[:, [1, 0, 2]] * [-1, 1, 1])*rng.uniform(.5, 5, (35, 1))
        xyz[:12] = rng.normal(size=(12, 3))*5
        fit = solve_levelled(xyz, q)
        self.assertIsNotNone(fit)
        self.assertAlmostEqual(fit.yaw, np.pi/2, places=5)
        np.testing.assert_allclose(fit.centre, centre, atol=1e-5)
        self.assertTrue(fit.inliers[12:].all())
        self.assertFalse(fit.inliers[:12].any())

    def test_reject_weak_and_invalid(self):
        from caveflow.handheld import solve_levelled
        p = np.arange(30).reshape(10, 3)
        self.assertIsNone(solve_levelled(p, np.tile([1., 0., 0.], (10, 1))))
        self.assertIsNone(solve_levelled(p[:4], p[:4]))
        self.assertIsNone(solve_levelled(p, np.tile([1., .01, .1], (10, 1))))
        with self.assertRaises(ValueError):
            solve_levelled(p, np.zeros_like(p))

    def test_stationary_subset(self):
        from caveflow.handheld import quiet_bias
        bias = np.array([.01, .014, -.02])
        rows = np.tile(bias, (240, 1))
        rows[:120:2] += 1.
        est, n = quiet_bias(rows, 20, spread_rad_s=.01)
        self.assertEqual(n, 6)
        np.testing.assert_allclose(est, bias)
        with self.assertRaises(ValueError):
            quiet_bias(rows[:120], 20, spread_rad_s=.01)

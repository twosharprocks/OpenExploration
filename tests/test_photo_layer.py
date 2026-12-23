import unittest
import numpy as np
from caveflow.photo_layer import best, pair_calibration, transfer, consensus


class PhotoTests(unittest.TestCase):
    def test_sparse_ids(self):
        np.testing.assert_array_equal(best(np.array([2, 2, 0]), np.array([2, 3, 1]), 4), [2, -1, 1, -1])

    def test_unhelpful_or_small_transfer(self):
        x = np.full((240, 3), 65.)
        hold = np.arange(len(x)) % 3 == 0
        y = np.where(hold[:, None], x, 140.)
        model = pair_calibration(x, y, hold)
        self.assertFalse(model['active'])
        np.testing.assert_array_equal(transfer(x, model), x)
        self.assertFalse(pair_calibration(x[:10], y[:10], hold[:10])['active'])

    def test_usable_transfer(self):
        x = np.repeat(np.arange(20., 100.), 3)[:, None] * np.ones((1, 3))
        model = pair_calibration(x, x*1.5, np.arange(len(x)) % 3 == 0)
        self.assertTrue(model['active'])
        self.assertLess(model['trial'][0], model['before'][0])

    def test_transient_rejected_and_gap_preserved(self):
        rgb = np.array([[105, 88, 67], [104, 86, 70], [230, 40, 30], [83, 72, 66]])
        mean, keep, weights, top = consensus(np.array([0, 0, 0, 2]), rgb, np.ones(4), 3)
        self.assertEqual(top[1], -1)
        self.assertFalse(keep[2])
        self.assertEqual(weights[2], 0.)
        np.testing.assert_allclose(mean[0], [104.5, 87, 68.5], atol=.2)
        np.testing.assert_allclose(mean[2], rgb[3])

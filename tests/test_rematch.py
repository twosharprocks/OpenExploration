import unittest
import numpy as np

from caveflow.feature_review import angles
from caveflow.pose_probe import Rays, groups, pool, profile, totals
from caveflow.ray_check import compare, project
from caveflow.rematch import components, pairs


def fixture(span=.4):
    c = np.array([[-span, 0., 0.], [span, 0., 0.], [0., -span, 0.], [0., span, 0.]])
    p = np.tile(np.diag([500., 500., 1.]), (4, 1, 1))
    points = np.array([[.05, .1, 2.], [.2, 0., 2.5], [0., 0., 3.]])
    image = np.tile(np.arange(4), 3)
    track = np.repeat(np.arange(3), 4)
    uvw = (points[track]-c[image]) @ p[0]
    return points, dict(centre=c, image=image, track=track, side=np.array(list('AABB')),
                        camera=np.ones(4, int), projection=p, uv=uvw[:, :2]/uvw[:, 2:])


class Rematching(unittest.TestCase):
    def test_sequence_never_links_different_cameras(self):
        self.assertEqual(list(pairs([1, 2, 1, 1, 2], 1)), [(0, 2), (2, 3), (1, 4)])

    def test_distinct_views_and_both_splits(self):
        edges = [(.4, (0,0), (1,0)), (.5, (1,0), (2,0)), (.6, (2,0), (3,0)),
                 (.7, (0,1), (1,0))]
        self.assertEqual(components(edges, 'AABB'), [[(0,0), (1,0), (2,0), (3,0)]])
        self.assertEqual(components(edges, 'AAAB'), [])

    def test_disjoint_ray_intersections_and_shared_shift(self):
        xyz, data = fixture()
        a, b = Rays(data, 'A'), Rays(data, 'B')
        self.assertTrue((angles(a) > 3).all())
        for mode in ['translation', 'common']:
            c = data['centre'] + profile(data, mode)[:, None]*[.1,0.,0.]
            x, _, ok = a.solve(c)
            y, _, ok2 = b.solve(c)
            self.assertTrue(np.all(ok & ok2))
            np.testing.assert_allclose(x, xyz+[.1,0.,0.], atol=1e-10)
            miss = project(a, c, y, np.zeros(len(c)))[:, 0]
            if mode == 'common':
                np.testing.assert_allclose(x, y, atol=1e-10)
                np.testing.assert_allclose(miss, 0., atol=1e-10)
            else:
                np.testing.assert_allclose(y, xyz, atol=1e-10)
                self.assertTrue((miss > .09).all())

    def test_small_angle_and_incompatible_rays(self):
        _, d = fixture(.001)
        self.assertFalse(Rays(d, 'A').solve(d['centre'])[2].any())
        _, d = fixture()
        d['uv'][0, 1] += 18.
        np.testing.assert_array_equal(Rays(d, 'A').solve(d['centre'])[2], [False,True,True])

    def test_link_and_density(self):
        xyz = np.array([[.01,0,0],[.02,0,0],[.11,0,0],[.21,0,0]])
        idx, group = groups(xyz, np.array([1.,.1,1.,1.]), np.ones(4,bool))
        self.assertEqual(list(idx), [1,2,3])
        v = pool(xyz, np.ones(4,bool), idx, group, 1)
        self.assertAlmostEqual(v[0,0], .11)
        self.assertTrue(np.isnan(pool(xyz, np.array([1,0,1,1],bool), idx, group, 1)).all())

    def test_missing_and_existing_alerts(self):
        before = np.array([.01,.06,.01,np.nan])
        after = np.array([[np.nan,.07,np.nan,.09]])
        mask = np.ones(4,bool)
        counts = totals(after, before, mask)
        self.assertEqual(counts, dict(eligible=3, original_flags=1, tests=2, flagged=0, lost=2))
        ray = np.zeros((2,4,3))
        ray[1,0] = [.06, 12., .1]
        stats = compare(before[:,None], after[:,:,None], ray, mask)
        self.assertEqual((stats['lost'],stats['recovered'],stats['unresolved']), (2,1,1))
        self.assertEqual(stats['local_combined'],1)

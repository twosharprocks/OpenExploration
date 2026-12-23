import unittest
import numpy as np
from caveflow.visit import evaluate


def cameras():
    rng = np.random.default_rng(42)
    R = np.array([[0., -1., 0.], [1., 0., 0.], [0., 0., 1.]])
    return [dict(id=str(j), group=j//2, local=x.tolist(), rotation=np.eye(3).tolist(),
                 reference_m=(2*R@x+[7,8,9]).tolist(), reference_rotation=R.tolist())
            for j, x in enumerate(rng.normal(size=(36,3)))]


class VisitTest(unittest.TestCase):
    def test_independent_groups(self):
        report = evaluate(cameras()[::-1])
        self.assertTrue(report["within_limits"])
        for i, fold in enumerate(report["folds"]):
            self.assertEqual(fold["groups"], list(range(i*6, (i+1)*6)))
            self.assertEqual(fold["fit"], 24)
            self.assertAlmostEqual(fold["scale"], 2)
            self.assertLess(fold["centres_m"]["maximum"], 1e-10)

    def test_failed_rotation_and_displacement(self):
        rows = cameras()
        for row in rows[-6:]:
            row["reference_rotation"] = np.eye(3).tolist()
            row["reference_m"][0] += .4
        result = evaluate(rows)
        self.assertFalse(result["within_limits"])
        self.assertAlmostEqual(result["folds"][-1]["angles_deg"]["p90"], 90.)
        self.assertAlmostEqual(result["folds"][-1]["centres_m"]["p90"], .4)

    def test_reject_bad_controls(self):
        for key, value in [("id","2"), ("rotation",(-np.eye(3)).tolist()),
                           ("group",True), ("local",[np.nan,1.,2.])]:
            rows = cameras()
            rows[0][key] = value
            with self.assertRaises(ValueError):
                evaluate(rows)
        with self.assertRaises(ValueError):
            evaluate(cameras()[:6])

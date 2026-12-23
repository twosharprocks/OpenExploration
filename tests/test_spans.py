import contextlib
import csv
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from caveflow.__main__ import main, sha
from caveflow.blocks import blocked, trimmed_fit
from caveflow.spans import evaluate, influence


class Spans(unittest.TestCase):
    def setUp(self):
        self.p = {"A": ((0, 0, 0), "one"), "B": ((0, 2, 0), "two"),
                  "C": ((0, 0, 2), "three")}
        self.ab = {"from": "A", "to": "B", "length_m": 2}

    def test_angular_wrap_and_vertical(self):
        az = dict(self.ab, bearing_deg=359)
        result = evaluate(self.p, [az, dict(az, to="C")], .1, 2)
        self.assertEqual(result[0]["delta_deg"], 1)
        self.assertFalse(result[0]["review"])
        self.assertEqual(result[1]["review"], "undefined bearing")
        self.assertIsNone(result[1]["delta_deg"])
        self.assertEqual(evaluate(self.p, [az], .1, .5)[0]["review"], "bearing")
        self.assertFalse(evaluate(self.p, [dict(self.ab, to="C")], .1)[0]["review"])
        self.assertIsNone(influence(result)[0]["max_abs_m_left"])

    def test_input_validation(self):
        for changes in ({"length_m": 0}, {"length_m": "nan"}, {"to": "A"}, {"to": "X"},
                        {"bearing_deg": 360}, {"bearing_deg": -1}):
            with self.assertRaises(ValueError):
                evaluate(self.p, [dict(self.ab, **changes)], .1, 5)
        for obs in ([], [self.ab, {"from": "B", "to": "A", "length_m": 2}]):
            with self.assertRaises(ValueError):
                evaluate(self.p, obs, .1)

    def test_workflow(self):
        with TemporaryDirectory() as temp:
            base = Path(temp)
            stations, checks = base/"stations.csv", base/"checks.csv"
            stations.write_text("station,x_m,y_m,z_m,group\nA,0,0,0,west\nB,2,0,0,east\n"
                                "C,0,2,0,west\nD,2,2,0,north\n")
            checks.write_text("from,to,length_m,bearing_deg\nA,B,1.5,90\nC,D,1.5,\nB,D,2,0\n")
            def run(folder, *args):
                argv = ["caveflow", "spans", str(stations), str(base/folder),
                        "--checks", str(checks), "--limit", ".1", *args]
                with patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
                    return main()
            for flags in (["--north", "grid"], ["--angle-limit", "5"]):
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    run("bad", *flags)
            self.assertFalse((base/"bad").exists())
            opts = ["--north", "grid", "--angle-limit", "5"]
            self.assertEqual(run("review", *opts), 2)
            out = base/"review"
            info = json.loads((out/"run.json").read_text())
            self.assertEqual((info["status"], info["flagged"]), ("REVIEW", 2))
            self.assertEqual(info["checks_sha256"], sha(checks))
            with (out/"groups.csv").open() as f:
                g = next(csv.DictReader(f))
            self.assertEqual((g["group"], g["flagged_left"], g["spans_left"]), ("west", "0", "1"))
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                run("review", *opts)
            checks.write_text("from,to,length_m\nB,D,2\n")
            self.assertEqual(run("good"), 0)


class Placement(unittest.TestCase):
    def test_withheld_and_guarded(self):
        rng = np.random.default_rng(41)
        x = rng.normal(size=(30, 3))
        x[10] = x[0] + .001
        groups = np.repeat([1, 2, 3], 10)
        y = x[:, [1, 2, 0]] * 1.2 + [4, 2, -3]
        z, audit = blocked(x, y, groups, guard=.01)
        np.testing.assert_allclose(z, y, atol=1e-10)
        self.assertEqual(audit[0]["guarded"], 1)
        altered = x.copy()
        altered[:11] += 20
        _, changed = blocked(altered, y, groups, guard=.01, trim=0)
        _, original = blocked(x, y, groups, guard=.01, trim=0)
        self.assertEqual(original[0], changed[0])
        self.assertEqual(original[0]["fitted"], 19)

    def test_reject_degenerate_or_too_few(self):
        x = np.arange(30).reshape(10, 3)
        with self.assertRaises(ValueError):
            trimmed_fit(x, x)
        with self.assertRaises(ValueError):
            blocked(x, x, [1]*10)
        with self.assertRaises(ValueError):
            blocked(x, x, [1]*5+[2]*5, guard=100)

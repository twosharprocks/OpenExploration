import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import numpy as np
from caveflow.coverage_stop import decision, remaining
from caveflow import recovery_pool


class CoverageStopTests(unittest.TestCase):
    def test_assess_counts_overlapping_patches_once(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for folder in ("bank", "patches", "checks"):
                (root/folder).mkdir()
            (root/"bank/bank.json").write_text("{}")
            (root/"views.json").write_text('{"groups":{"s000":{}, "s001":{}}}')
            (root/"evidence.json").write_text('{"baseline":"base"}')
            index = {}
            for name in ("s000-rim","s000-local"):
                mesh = root/"patches"/(name+".ply")
                mesh.write_bytes(b"fixture")
                digest = recovery_pool.sha(mesh)
                index[name] = {"sha256":digest}
                np.savez(root/"checks"/(name+".npz"),mesh=digest,baseline="base",
                         forward=np.zeros(1000),before=np.r_[np.zeros(40),.4,.4],
                         reverse=np.r_[np.ones(40),.03,.4],test=np.ones(42,bool),
                         intersections=0)
            (root/"patches/index.json").write_text(json.dumps(index))
            dest = root/"working"
            with patch.object(recovery_pool,"apply",side_effect=lambda *args: dest.mkdir()), patch("builtins.print"):
                recovery_pool.assess(root,root,root,root/"checks",dest)
            record = json.loads((dest/"decision.json").read_bytes())
            self.assertEqual(len(record["accepted"]),2)
            self.assertEqual(record["sections"]["s000"]["improvement_pct"],2.5)
            self.assertEqual(remaining(["s000","s001"],record),[])

    def test_threshold_is_relative_and_inclusive(self):
        a = np.r_[np.full(20, .10), .3, .4]
        b = a.copy()
        b[20] = .04
        self.assertTrue(decision(a,b,True)["continue_refinement"])
        self.assertFalse(decision(a,b,True,5.01)["continue_refinement"])
        self.assertEqual(decision(a,b,True)["improvement_pct"],5)
        self.assertEqual(decision(a,b,False)["covered_after"],20)
        self.assertFalse(decision(a,b,False)["continue_refinement"])

    def test_small_improvement_retained_and_losses_count(self):
        a = np.r_[np.zeros(40), .4, .3, .3]
        b = np.r_[.3, np.zeros(41), .3]
        result = decision(a,b,True)
        self.assertEqual((result["gained"],result["lost"],result["covered_after"]),(2,1,41))
        self.assertEqual(result["reason"],"below_threshold")
        self.assertTrue(decision(a,b,True,2)["continue_refinement"])
        self.assertFalse(decision(b,a,True,0)["continue_refinement"])

    def test_first_coverage_and_completion(self):
        self.assertTrue(decision([1,1],[0,1],True)["continue_refinement"])
        self.assertFalse(decision([1,1],[0,0],True)["continue_refinement"])
        self.assertFalse(decision([1],[1],True,0)["continue_refinement"])

    def test_fail_closed(self):
        for value in [-1,np.inf,np.nan]:
            with self.assertRaises(ValueError):
                decision([1],[0],True,value)
        for a in ([],[np.nan],[.1,.2],[-1]):
            with self.assertRaises(ValueError):
                decision(a,[0],True)
        previous={"sections":{"s1":{"continue_refinement":True},"s2":{"continue_refinement":False}}}
        self.assertEqual(remaining(["s2","s1"],previous),["s1"])
        with self.assertRaises(ValueError):
            remaining(["s3"],previous)

"""Stream isolation, evidence integrity and refinement decisions."""
import hashlib
from pathlib import Path
import tempfile
import unittest

import numpy as np
from caveflow.camera_holdout import partition
from caveflow.camera_pose_check import similarity, verify_database
from caveflow.camera_score import compare, local_test


class StreamSplit(unittest.TestCase):
    def setUp(self):
        self.ids = {f'{cam}-{i}':cam for cam in [1,2,3] for i in range(9)}
        self.photos = {n:n for n in self.ids}
        self.plan = [dict(id='p',core=[n for n in self.ids if 1<int(n[-1])<7],overlap=[])]

    def split(self, streams):
        return partition(self.plan,['p'],self.ids,self.photos,streams,1)[1]

    def test_exclusive(self):
        split = self.split([3,1])
        for side,c in zip('AB',[3,1]):
            self.assertEqual(split[side],[f'{c}-{i}' for i in range(1,8)])

    def test_reused_and_missing_cameras(self):
        for cameras in ([1,1],[1,4]):
            with self.assertRaises(ValueError):
                self.split(cameras)

    def test_duplicate_photo(self):
        self.photos['1-1'] = self.photos['3-4']
        with self.assertRaises(ValueError):
            self.split([1,3])

    def test_header_only(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'sample'
            buf = bytearray(128)
            buf[:16] = b'SQLite format 3\x00'
            original = hashlib.sha256(buf).hexdigest()
            buf[27] = buf[95] = 1
            path.write_bytes(buf)
            self.assertEqual(verify_database(path,original),'header counters only')
            self.assertEqual(path.read_bytes(),buf)
            buf[100] = 3
            path.write_bytes(buf)
            with self.assertRaises(ValueError):
                verify_database(path,original)

    def test_similarity(self):
        x = np.random.default_rng(2).normal(size=(20,3))
        y = x[:,[2,0,1]]*3+5
        r,s,t = similarity(x,y)
        np.testing.assert_allclose(x@r*s+t,y)
        r,_,_ = similarity(x,-y)
        self.assertAlmostEqual(np.linalg.det(r),1)
        with self.assertRaises(ValueError):
            similarity(x*0,y)


class StreamScore(unittest.TestCase):
    def test_net_stopping(self):
        a = np.r_[np.full(100,.02),np.ones(10)]
        b = np.r_[1.,np.full(104,.02),np.ones(5)]
        result = compare(a,b,[1.,2.])
        self.assertEqual(result['reason'],'below_threshold')
        self.assertEqual((result['gained'],result['lost']),(5,1))
        b[105] = .02
        self.assertTrue(compare(a,b,[1.,2.])['continue_refinement'])
        result = compare(a,b,[2.,1.])
        self.assertEqual(result['raw']['improvement_pct'],5.)
        self.assertEqual(result['reason'],'fit_rejected')

    def test_insufficient(self):
        self.assertEqual(compare(np.zeros(0),np.zeros(0),[0,0])['reason'],'no_samples')
        self.assertEqual(compare(np.zeros(8),np.zeros(8),[1,1])['reason'],'insufficient_overlap')

    def test_unchanged_and_distant_excluded(self):
        result = local_test(np.zeros((3,3)), np.array([True,False]),
                    dict(prior=np.array([.01,.01,.2]), experimental=np.zeros(3),
                         prior_face=np.array([0,1,0])))
        self.assertEqual(result['samples'],1)
        self.assertTrue(result['retrospective_only'])

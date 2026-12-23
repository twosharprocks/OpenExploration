import contextlib
import csv
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from caveflow import tags
from caveflow.__main__ import main

try:
    import cv2 as cv
except ImportError:
    cv = None


def read(p):
    with p.open(encoding="utf8",newline="") as f:
        return list(csv.DictReader(f))


def save(p,rows):
    with p.open("w",encoding="utf8",newline="") as f:
        w = csv.DictWriter(f,fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)


@unittest.skipUnless(hasattr(getattr(cv,"aruco",None),"ArucoDetector"),"requires tags extra")
class TestTags(unittest.TestCase):
    def cli(self,*args):
        argv=["caveflow","tags",*map(str,args)]
        with patch.object(sys,"argv",argv), contextlib.redirect_stdout(io.StringIO()):
            return main()

    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir=Path(t.name)
        self.kit=self.dir/"kit"
        self.cli("print",self.kit)
        self.reg=self.kit/"registry.csv"
        self.log=self.kit/"deployment.csv"
        self.d,_,self.codes=tags.reference(cv)
        self.src=self.dir/"one.png"
        self.frame=np.pad(np.kron(self.codes["OE-001"],np.ones((20,20),np.uint8)),40,
                          constant_values=255)
        cv.imencode(".png",self.frame)[1].tofile(self.src)
        self.flags=["--deployment","field-1","--registry",self.reg]

    def test_master(self):
        self.assertEqual(len(list((self.kit/"labels").glob("*.svg"))),10)
        self.assertEqual(len(tags.registry(self.reg)),10)
        self.assertEqual(tags.registry(self.reg)[10],("nominal_only","","","",64))
        self.assertTrue((self.kit/"OpenExploration-36h11-A4.pdf").read_bytes().startswith(b"%PDF"))
        self.cli("print",self.dir/"plain","--mount","plain")
        self.assertEqual(tags.registry(self.dir/"plain/registry.csv")[1][-1],72)
        with self.assertRaises(SystemExit),contextlib.redirect_stderr(io.StringIO()):
            self.cli("print",self.kit)

    def test_all_corner_rotations(self):
        d,t,_ = tags.reference(cv)
        det=cv.aruco.ArucoDetector(d)
        reg=tags.registry(self.reg)
        for key,bits in self.codes.items():
            marker=np.pad(np.kron(bits,np.ones((20,20),np.uint8)),40,constant_values=255)
            for turn in range(4):
                r,=tags.observations(det,t,np.rot90(marker,turn).copy(),reg,40)
                self.assertEqual(r["label"],key)
                self.assertFalse(r["review"])
                expected=np.roll([[40,40],[199,40],[199,199],[40,199]],turn,axis=0)
                np.testing.assert_allclose([[r[f"c{k}_x"],r[f"c{k}_y"]] for k in range(4)],expected,atol=1)

    def test_reject_bad_registry(self):
        orig=read(self.reg)
        for change in [dict(tag_id="2"),dict(family="other"),dict(measured_width_mm="64"),
                       dict(measured_width_mm="nan",measured_height_mm="64",
                            measured_on="2026-01-01",uncertainty_mm="0.1")]:
            save(self.reg,[dict(orig[0],**change),*orig[1:]])
            with self.assertRaises(ValueError):
                tags.registry(self.reg)

    def test_placement(self):
        def scan(name,*extra):
            dest=self.dir/name
            self.assertEqual(self.cli("detect",self.src,dest,*self.flags,*extra),0)
            return read(dest/"detections.csv")[0]["use"]
        logs=read(self.log)
        for r in logs:
            r.update(deployment="field-1",stability="unused")
        logs[0].update(placed_at="10:00",landmark="rock",stability="fixed",placement_photo="one")
        save(self.log,logs)
        audit=["--deployment","field-1"]
        self.assertEqual(self.cli("audit",self.log,self.dir/"pending",*audit),2)
        logs[0]["recovered_at"]="11:00"
        save(self.log,logs)
        self.assertEqual(self.cli("audit",self.log,self.dir/"done",*audit),0)
        self.assertEqual(scan("a","--log",self.log),"tie_candidate")
        rr=read(self.reg)
        rr[0].update(measured_width_mm="64",measured_height_mm="64.1",
                     measured_on="2026-01-01",uncertainty_mm="0.1")
        save(self.reg,rr)
        self.assertEqual(scan("b"),"identity_only")
        self.assertEqual(scan("c","--log",self.log),"scale_candidate")
        logs[0]["stability"]="moved"
        save(self.log,logs)
        self.assertEqual(scan("d","--log",self.log),"identity_only")
        with self.assertRaises(ValueError):
            tags.account(self.log,"other-deployment")

    def test_review(self):
        unknown=np.pad(cv.aruco.generateImageMarker(self.d,30,160),40,constant_values=255)
        cv.imencode(".png",np.hstack([self.frame,self.frame,unknown]))[1].tofile(self.src)
        out=self.dir/"dup"
        self.assertEqual(self.cli("detect",self.src,out,*self.flags),2)
        self.assertEqual(sorted(r["review"] for r in read(out/"detections.csv")),
                         ["duplicate_id","duplicate_id","unknown_id"])
        cv.imencode(".png",np.full_like(self.frame,255))[1].tofile(self.src)
        self.assertEqual(self.cli("detect",self.src,self.dir/"blank",*self.flags),2)
        self.assertFalse(read(self.dir/"blank/detections.csv"))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"needs FFmpeg")
    def test_multistream(self):
        movie=self.dir/"twin.mkv"
        subprocess.run(["ffmpeg","-v","error","-loop","1","-framerate","4","-i",str(self.src),
                        "-map","0:v","-map","0:v","-t","1","-c:v","ffv1",str(movie)],check=True)
        dest=self.dir/"video"
        self.assertEqual(self.cli("detect",movie,dest,*self.flags,"--stride","2"),0)
        self.assertEqual(json.loads((dest/"run.json").read_text())["frames_scanned"],4)
        self.assertEqual([(r["stream"],r["frame"],float(r["pts_s"])) for r in read(dest/"detections.csv")],
                         [("0","0",0.),("0","2",.5),("1","0",0.),("1","2",.5)])

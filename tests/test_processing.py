"""Exercise genuine exports and checkpoint recovery with disposable sources."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from PIL import Image

from caveflow import doctor, processing, project
from caveflow.storage import Storage


def system(*args):
    return {"version":"test","ready":True,"issues":[],"storage":{},
            "checks":{n:dict(ok=True,core=n in doctor.CORE,detail="test")
                      for n in (*doctor.CORE,*doctor.PACKAGES,*doctor.PROGRAMS)}}


class Processing(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base=Path(temp.name).resolve()
        self.src=self.base/"field"
        self.src.mkdir()
        self.csv=self.src/"shots.csv"
        self.csv.write_bytes((Path(__file__).resolve().parents[1]/"examples"/"shots.csv").read_bytes())
        self.info=project.save(project.make(self.base/"pilot",[project.source("auto",self.src,"dry")]))
        mock=patch.object(doctor,"diagnose",system)
        mock.start()
        self.addCleanup(mock.stop)

    def test_pause_reopen_and_damaged_result(self):
        self.assertEqual(processing.run(self.info)["status"],"Ready")
        self.assertFalse((self.base/"pilot"/"guided").exists())
        s=processing.run(self.info,action="run",pause=lambda:True)
        self.assertEqual(s["done"],1)
        loaded=project.load(self.base/"pilot")
        end=processing.run(loaded, action="run")
        self.assertEqual(end["status"],"Complete",end)
        self.assertEqual(end["rows"][0],s["rows"][0])
        self.assertIn("0.033 m",end["rows"][2]["detail"])
        self.assertEqual(processing.run(loaded)["status"],"Complete")
        pdf=Path(end["rows"][2]["folder"])/"export"/"map.pdf"
        pdf.write_bytes(b"truncated")
        self.assertEqual(processing.run(loaded)["done"],2)
        again=processing.run(loaded,action="run")
        self.assertEqual(again["status"],"Complete")
        self.assertEqual(end["rows"][:2],again["rows"][:2])
        self.assertNotEqual(end["rows"][2]["folder"],again["rows"][2]["folder"])
        self.assertEqual(pdf.read_bytes(),b"truncated")

    def test_abrupt_interrupt(self):
        def interrupt(state,msg):
            if state["rows"][1]["status"]=="Running":
                raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            processing.run(self.info,action="run",notify=interrupt)
        status=processing.run(self.info)
        self.assertEqual(status["status"],"Interrupted")
        resumed=processing.run(self.info,action="next")
        self.assertEqual(resumed["done"],2)
        self.assertEqual(resumed["rows"][0],status["rows"][0])
        self.assertNotEqual(resumed["rows"][1]["attempt"],status["rows"][1]["attempt"])

    def test_interrupt_between_stages(self):
        def interrupt(state,msg):
            if state["done"]==1 and state["rows"][1]["status"]=="Waiting":
                raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            processing.run(self.info,action="run",notify=interrupt)
        status=processing.run(self.info)
        self.assertEqual(status["status"],"Paused")
        resumed=processing.run(self.info,action="next")
        self.assertEqual(resumed["done"],2)
        self.assertEqual(resumed["rows"][0],status["rows"][0])

    def test_new_snapshot_and_revision(self):
        s=processing.run(self.info,action="next")
        before=self.csv.stat()
        self.csv.write_bytes(self.csv.read_bytes().replace(b"Entry",b"Start"))
        os.utime(self.csv,ns=(before.st_atime_ns,before.st_mtime_ns))
        self.assertEqual(processing.run(self.info,action="run")["status"],"Changed")
        again=processing.run(self.info,action="next",fresh=True)
        self.assertEqual(again["number"],2)
        self.assertTrue(Path(s["rows"][0]["folder"]).exists())
        new=project.save(dict(self.info,min_improvement_pct=4),self.info)
        with self.assertRaises(ValueError):
            processing.run(self.info,action="next")
        self.assertEqual(processing.run(new)["done"],0)

    def test_fail_closed_and_retry(self):
        s=processing.run(self.info,action="run",limit=.001)
        self.assertEqual(s["status"],"Stopped")
        self.assertEqual(s["done"],2)
        self.assertIn("tolerance",s["rows"][2]["detail"])
        self.assertEqual(s["rows"][-1]["status"],"Waiting")
        with self.assertRaises(ValueError):
            processing.run(self.info,action="run",limit=1)
        with self.assertRaises(ValueError):
            processing.run(self.info,action="next",fresh=True,limit=float("nan"))

    def test_surface_confirmation(self):
        (self.src/"floor.ply").write_text("ply\nformat ascii 1.0\nelement vertex 4\n"
                "property float x\nproperty float y\nproperty float z\nend_header\n"
                "0 0 0\n1 1 1\n0 1 0\n1 0 1\n")
        s=processing.run(self.info,action="run")
        self.assertEqual(s["status"],"Stopped")
        self.assertIn("metres",s["rows"][2]["detail"])
        result=processing.run(self.info,action="next",metric=True)
        self.assertEqual(result["rows"][2]["status"],"Review",result)

    def test_camera_and_profile(self):
        Image.new("RGB",(8,6)).save(self.src/"image.jpg")
        layout=Storage(self.base/"demo.toml",self.src,self.base/"jobs",self.base/"tmp",self.base/"out")
        info=project.save(project.make(layout.working/"run",self.info["sources"],layout=layout),layout=layout)
        s=processing.run(info,layout,action="next")
        self.assertTrue(Path(s["output"]).is_relative_to(layout.output))
        self.assertTrue((layout.working/"run"/"guided").exists())
        s=processing.run(info,layout,action="next")
        self.assertEqual(s["status"],"Paused")
        self.assertEqual([r["kind"] for r in s["rows"]],["inspect","plan","survey","media","validate"])
        self.assertEqual(len(list(self.src.iterdir())),2)

    def test_bad_recording_blocks_processing(self):
        (self.src/"01.bag").write_bytes(b"#ROSBAG V2.0\n")
        result=processing.run(self.info,action="run")
        self.assertEqual(result["status"],"Stopped")
        self.assertEqual(result["rows"][result["done"]]["kind"],"bag")

    def test_review_only_photo(self):
        gallery=self.base/"gallery"
        gallery.mkdir()
        for n in range(7):
            Image.new("RGB",(8,6)).save(gallery/f"test{n}.png")
        p=project.save(project.make(self.base/"image",[project.source("photo",gallery,"dry")]))
        s=processing.run(p,action="run")
        self.assertEqual(s["status"],"Complete")
        self.assertIn("5 of 5",s["rows"][2]["detail"])
        file=Path(s["rows"][-1]["folder"])/"summary.json"
        self.assertIn("still require reconstruction",json.loads(file.read_bytes())["result"])

    def test_changed_during_run(self):
        def modify(s,msg):
            if s["rows"][-1]["status"]=="Running":
                (self.src/"added.txt").write_text("new")
        s=processing.run(self.info,action="run",notify=modify)
        self.assertEqual(s["status"],"Stopped")
        self.assertEqual(processing.run(self.info)["status"],"Changed")

"""Synthetic folders only. No scanner, GPU, display or external tools required."""
import contextlib
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from PIL import Image

from caveflow import __main__ as cli, doctor, inspection, planning, project
from caveflow.storage import Storage


class Preparation(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base=Path(temp.name).resolve()
        self.folder=self.base/"review"
        self.src=self.base/"source"
        self.src.mkdir()
        self.env=patch.dict(os.environ)
        self.env.start()
        self.addCleanup(self.env.stop)
        os.environ.pop("CAVEFLOW_CONFIG",None)

    def data(self,kind="auto",medium="unknown"):
        return project.make(self.folder,[project.source(kind,self.src,medium)])

    def invoke(self,*args,code=0):
        result=io.StringIO()
        with contextlib.redirect_stdout(result):
            self.assertEqual(cli.main([*map(str,args),"--json"]),code)
        return json.loads(result.getvalue())

    def test_multiple_input_types(self):
        for name,raw in (("Raven.bag",b"#ROSBAG V2.0\n"),
                         ("calib.json",b'{"camera_info":{}}'),
                         ("X5-01.insv",b"video"),("X4_030.mp4",b"video"),("a.insv",b"360"),
                         ("DJI_0133.JPG",b"test"),("normal.png",b"test"),
                         ("trip.xml",b"<divelog/>"),("measurements.csv",b"distance,azimuth,depth"),
                         ("markers.csv",b"label,tag_id,family"),("cave.csv",b"from,to,length_m,bearing_deg"),
                         ("survey.ply",b"ply"),("clip.mov",b"movie")):
            (self.src/name).write_bytes(raw)
        result=inspection.inspect(self.data())
        types=set(result["sources"][0]["observed"])
        self.assertEqual(types,set(project.KINDS)-{"auto"})
        self.assertEqual(result["sources"][0]["files"],13)
        self.assertFalse(self.folder.exists())

    def test_metadata_and_duplicates(self):
        (self.src/"sub").mkdir()
        for parent in (self.src,self.src/"sub"):
            img=Image.new("RGB",(4,4))
            exif=img.getexif()
            exif[306]="2024:08:15 10:01:00"
            img.save(parent/"photo.jpg",exif=exif)
        before=sorted(x.name for x in self.src.rglob("*"))
        result=inspection.inspect(self.data("drone"),samples=1,hash_photos=True)
        row=result["sources"][0]
        self.assertEqual(row["first"],"2024-08-15T10:01:00")
        self.assertEqual(row["samples"],1)
        self.assertEqual(len(result["possible_duplicates"]),1)
        self.assertEqual(len(result["duplicate_photos"]),1)
        self.assertEqual(before,sorted(x.name for x in self.src.rglob("*")))

    def test_explicit_camera_and_clock_warning(self):
        other=self.base/"second"
        other.mkdir()
        (other/"20260519_090300.bag").write_bytes(b"#ROSBAG V2.0\n")
        (self.src/"X4_20260517_123005.insv").write_bytes(b"sample")
        p=self.data("x5","dry")
        p["sources"].append(project.source("raven",other,"dry"))
        row=inspection.inspect(p)["sources"][0]
        self.assertEqual(row["types"],{"x5":1})
        self.assertEqual(row["observed"],{"x4":1})
        self.assertTrue(any("dates differ" in s for s in row["warnings"]))
        self.assertTrue(any("X4" in s for s in row["warnings"]))

    def test_overlapping_folders(self):
        with self.assertRaises(ValueError):
            project.make(self.src/"run",[project.source("auto",self.src)])
        with self.assertRaises(ValueError):
            project.make(self.folder,[project.source("auto",self.src),project.source("x5",self.src/"nested")])
        with self.assertRaises(ValueError):
            project.make(self.folder,[],float("nan"))
        self.assertFalse(self.folder.exists())

    def test_project_revisions_and_reports(self):
        one=project.save(self.data())
        old=inspection.inspect(one)
        raw=(self.folder/"project.json").read_bytes()
        two=project.save(self.data("x4","dry"),one)
        self.assertEqual(two["revision"],2)
        self.assertEqual(project.save(two,two),two)
        self.assertEqual((self.folder/"project.json").read_bytes(),raw)
        with self.assertRaises(ValueError):
            project.save_report(one,old)
        with self.assertRaises(ValueError):
            project.save(self.data(),one)
        with self.assertRaises(FileExistsError):
            project.save(self.data())

    def test_profile(self):
        config=self.base/"example.toml"
        config.write_text("[storage]\nsource='source'\nworking='work'\ncache='cache'\noutput='out'\n")
        flags=["--config",config]
        (self.src/"survey.csv").write_text("from,to,length_m,bearing_deg\n")
        p=self.invoke(*flags,"init","Example","--source","survey",".","--min-improvement-pct","7")
        self.assertEqual(p["min_improvement_pct"],7)
        self.assertEqual(Path(p["project"]),self.base/"work"/"Example")
        self.assertEqual(Path(p["sources"][0]["folder"]),self.src)
        report=self.invoke(*flags,"inspect","Example","--save")
        self.assertEqual(Path(report["saved_as"]).parent,Path(p["project"]))
        self.assertFalse((self.base/"cache").exists())
        self.assertFalse((self.base/"out").exists())
        with self.assertRaises(ValueError):
            project.make("Example",[project.source("auto",self.base/"work"/"d")],layout=Storage.load(config).checked())

    def test_missing_and_invalid_source(self):
        self.invoke("init",self.folder,"--source","auto",self.src/"lost")
        self.assertFalse(self.invoke("inspect",self.folder,code=2)["complete"])
        (self.src/"bad.bag").write_bytes(b"not ros")
        self.assertFalse(inspection.inspect(self.data())["complete"])
        self.assertFalse(inspection.inspect(self.data("photo"))["complete"])

    def test_optional_tools_and_plan(self):
        with patch.object(doctor,"probe",side_effect=FileNotFoundError("test")), \
             patch.object(doctor,"package",side_effect=lambda n:(n in doctor.CORE,"test")):
            self.assertTrue(self.invoke("doctor")["ready"])
            (self.src/"shots.csv").write_text("from,to,length_m,bearing_deg\n")
            self.invoke("init",self.folder,"--source","survey",self.src)
            self.assertEqual(self.invoke("plan",self.folder)["blockers"],[])
            (self.src/"X5-01.insv").write_bytes(b"fake")
            result=self.invoke("plan",self.folder,code=2)
            self.assertIn("FFprobe",result["required"])
            self.assertTrue(result["blockers"])

    def test_dry_and_underwater(self):
        dry=self.base/"scan"
        dry.mkdir()
        (dry/"lidar.bag").write_bytes(b"#ROSBAG V2.0\n")
        (self.src/"video.insv").write_bytes(b"fake")
        data=project.make(self.folder,[project.source("raven",dry,"dry"),project.source("x5",self.src,"wet")],6)
        system={"checks":{k:{"ok":True} for k in set(doctor.CORE)|set(doctor.PACKAGES)|set(doctor.PROGRAMS)},
                "storage":{"working":{"free_bytes":1}},"issues":[]}
        result=planning.plan(data,inspection.inspect(data),system)
        self.assertIn("Raven",planning.describe(result))
        self.assertIn("waterline",planning.describe(result))
        self.assertIn("6%",planning.describe(result))
        self.assertEqual(len(result["pilot_bytes"]),2)
        self.assertTrue(any("space" in s for s in result["blockers"]))

    def test_core_missing(self):
        with patch.object(doctor,"package",return_value=(False,"test")), \
             patch.object(doctor,"probe",side_effect=FileNotFoundError("test")):
            self.assertFalse(self.invoke("doctor",code=2)["ready"])

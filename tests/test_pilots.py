"""Tiny offline checks for the shared guided reconstruction paths."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from caveflow import doctor, pilots, processing, project
from caveflow.storage import Storage
from test_processing import system
from test_raven_run import recording


class Pilots(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name).resolve()
        self.src=self.base/"raw"
        self.src.mkdir()
        check=patch.object(doctor,"diagnose",system)
        check.start()
        self.addCleanup(check.stop)

    def project(self,kind="photo",medium="wet"):
        return project.save(project.make(self.base/"pilot",[project.source(kind,self.src,medium)]))

    def photos(self):
        for i in range(5):
            Image.new("RGB",(24,16),(60+i,30,50)).save(self.src/f"{i}.png")

    def test_dry_geometry_and_raw_360_stay_separate(self):
        for kind,medium in [("photo","dry"),("x5","wet"),("auto","wet"),("video","wet")]:
            info={"sources":[project.source(kind,self.src,medium)]}
            with self.assertRaisesRegex(ValueError,"Camera photos"):
                pilots.stages(info,[],pilots.settings({"photos":"sparse"}))

    def test_preflight(self):
        for options in (dict(camera="PINHOLE",params="-1,5,3,1"),dict(camera="OPENCV_FISHEYE"),
                        dict(params="nan,2,2,0"),dict(reserve_gib=-1),dict(reserve_gib="inf"),
                        dict(raven="true"),dict(photos="auto"),dict(camera="other")):
            with self.subTest(options=options),self.assertRaises(ValueError):
                pilots.settings({"photos":"sparse"}|options)
        with self.assertRaisesRegex(ValueError,"GiB"):
            pilots.capacity(self.src,None,pilots.DEFAULT,2**63)

    def test_confirmation_and_restart(self):
        self.photos()
        info=self.project()
        self.assertNotIn("sparse",[r["kind"] for r in processing.run(info)["rows"]])
        cfg={"photos":"dense","reserve_gib":0}
        preview=processing.run(info,reconstruction=cfg)
        self.assertEqual([r["kind"] for r in preview["rows"]][-3:],["sparse","dense","validate"])
        self.assertFalse((self.base/"pilot"/"guided").exists())
        def fake(src,dest,*args):
            (dest/"test.txt").write_text("registered")
            return "review poses",True
        with patch.object(doctor,"executable",return_value="unused"),patch.object(pilots,"register",fake), \
                patch.object(pilots,"densify") as dense:
            state=processing.run(info,action="run",reconstruction=cfg)
            dense.assert_not_called()
        self.assertEqual(state["status"],"Paused",state)
        self.assertEqual(state["rows"][state["done"]]["kind"],"dense")
        self.assertEqual(processing.run(info)["pilots"],pilots.settings(cfg))
        self.assertEqual(processing.run(info,reconstruction={"photos":"sparse"})["status"],"Changed")
        changed=processing.run(info,action="next",fresh=True)
        self.assertEqual(changed["number"],2)
        self.assertEqual(changed["pilots"]["photos"],"off")

    def test_reject_mixed_or_panorama_and_bad_model(self):
        self.photos()
        Image.new("RGB",(32,16)).save(self.src/"pano.jpg")
        with self.assertRaisesRegex(ValueError,"panorama"):
            pilots.register(self.src,self.base/"out",pilots.settings({"photos":"sparse"}),None,"unused",None)
        prior=self.base/"prior"
        for name in ("0","1"):
            (prior/"sparse"/"models"/name).mkdir(parents=True)
        with self.assertRaisesRegex(ValueError,"one connected"):
            pilots.densify(self.src,None,None,prior,{},None,"unused",None)

    @unittest.skipUnless(importlib.util.find_spec("scipy"),"Install the raven extra")
    def test_foreign_audit_rejected(self):
        from caveflow import raven_review
        with self.assertRaisesRegex(ValueError,"another scan"):
            raven_review.finish({"sha256":"first"},{"source":"another"},None,self.base)
        self.assertFalse((self.base/"local.ply").exists())

    @unittest.skipUnless(importlib.util.find_spec("scipy"),"Install the raven extra")
    def test_sensor_profile_and_cache_damage(self):
        bag=self.src/"sensor.bag"
        bag.write_bytes(recording())
        profile=self.base/"profile.toml"
        profile.write_text('[storage]\nsource="raw"\nworking="w"\ncache="c"\noutput="o"\n')
        layout=Storage.load(profile).checked()
        info=project.save(project.make("pilot",[project.source("raven",self.src,"dry")],layout=layout),layout=layout)
        s=processing.run(info,layout,action="run",reconstruction={"raven":True,"reserve_gib":0})
        self.assertEqual(s["status"],"Complete",s)
        by={r["kind"]:r for r in s["rows"]}
        self.assertTrue((Path(by["preview"]["folder"])/"export"/"model.glb").is_file())
        review=json.loads((Path(by["audit"]["folder"])/"review.json").read_bytes())
        self.assertGreater(review["count"],400)
        self.assertEqual(review["tracking"]["count"],60)
        self.assertEqual(len(list(layout.working.rglob("track.npz"))),2)
        self.assertEqual(processing.run(info,layout)["status"],"Complete")
        cache=next(layout.cache.rglob("returns.f32"))
        with cache.open("ab") as f:
            f.write(b"damaged")
        retry=processing.run(info,layout)
        self.assertEqual(retry["status"],"Retry")
        self.assertEqual(retry["rows"][retry["done"]]["kind"],"decode")
        self.assertEqual(bag.read_bytes(),recording())

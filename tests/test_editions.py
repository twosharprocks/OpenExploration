"""Synthetic sheets, with no site or organisation assets."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
from caveflow.__main__ import main
from caveflow.editions import load, denominator
from caveflow.section_lines import trace, prepare
from examples.floor import generate


class Editions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cfg = dict(title="Example", author="Survey team", north="grid",
                        style="CEGSA-printable",organisation="Example society")
        self.recipe = self.root/"recipe.json"

    def run_map(self, folder, surface=False):
        self.recipe.write_text(json.dumps(self.cfg))
        out = self.root/folder
        args = (["surface",self.root/"mesh/floor.ply",out,"--metres-z-up","--editions",self.recipe]
                if surface else ["maps",self.recipe,out])
        with patch.object(sys,"argv",["caveflow",*map(str,args)]), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(),0)
        data = json.loads((out/"run.json").read_text())
        for name in data["editions"]["files"]:
            self.assertIn(name,data["outputs"])
            self.assertTrue((out/name).read_bytes().startswith(b"%PDF-"))
        return data["editions"]["files"]

    def layers(self):
        self.cfg.update(plan="isolated.png",bounds_m=[0,0,8,24],scene="scene.png",
                        elevation="elevation.png",elevation_width_m=24,
                        sections=[dict(at_m=n,samples="cut.npy") for n in [4,10,16,21]])
        for filename,size in [("isolated",(80,240)),("scene",(80,240)),("elevation",(240,40))]:
            Image.new("RGB",size,"#967955").save(self.root/(filename+".png"))
        np.save(self.root/"cut.npy",np.array([[1.,0.],[2.,1.],[5.,2.],[6.,.5]]))

    def test_neutral_styles(self):
        self.layers()
        self.cfg.pop("organisation")
        for style, field, count in (("portrait", "organisation", 2), ("landscape", "website", 1)):
            self.cfg["style"] = style
            self.assertEqual(len(self.run_map("neutral-" + style)), count)
            cfg = load(self.recipe)[0]
            self.assertEqual(cfg["style"], style)
            self.assertEqual(cfg[field], "")

    def test_pair(self):
        self.layers()
        files = self.run_map("portrait")
        self.assertEqual(set(files),{"Map-A2-Sections.pdf","Map-A2-BW-Large.pdf"})
        a,b = files.values()
        self.assertIsNone(b["elevation_denominator"])
        self.assertLess(b["plan_denominator"],a["plan_denominator"])
        self.assertLess(b["sections_denominator"],a["sections_denominator"])
        self.assertGreater(b["plan_bar"]["top_mm"],570)
        self.assertEqual([s["ends_m"] for s in a["sections"]],[s["ends_m"] for s in b["sections"]])
        for sheet in (a,b):
            self.assertEqual(sheet["page_mm"],[420,594])
            bar = sheet["plan_bar"]
            self.assertAlmostEqual(bar["metres"]*1000/bar["mm"],sheet["plan_denominator"])
            self.assertGreater(sheet["sections"][0]["ends_mm"][0][1],sheet["sections"][-1]["ends_mm"][0][1])
        pdf = (self.root/"portrait/Map-A2-BW-Large.pdf").read_bytes()
        self.assertIn(b"/DeviceGray",pdf)
        self.assertNotIn(b"/DeviceRGB",pdf)

    def test_open_section(self):
        x = np.r_[np.arange(0,1,.01),np.arange(1.6,2.6,.01)]
        samples = np.column_stack([x,.009*np.sin(x*60)])
        lines = trace(samples)
        self.assertEqual(len(lines),2)
        for line in lines:
            self.assertGreater(np.ptp(line[:,0]),.8)
            self.assertFalse(np.any((line[:,0]>1.1)&(line[:,0]<1.5)))
        reviewed = {"sections":[{"lines_m":[a.tolist() for a in lines]}]}
        cuts = [(1,10,samples,"")]
        points,methods = prepare({"style":"cegsa-printable"},cuts)
        self.assertEqual(points,[[]])
        self.assertEqual(methods[0]["method"],"samples")
        saved,report = prepare(reviewed,cuts)
        self.assertEqual(report[0]["method"],"reviewed")
        np.testing.assert_array_equal(saved[0][0],lines[0])
        reviewed["sections"][0]["lines_m"][0][0][0] = 100
        with self.assertRaises(ValueError):
            prepare(reviewed,cuts)

    def test_landscape(self):
        self.layers()
        self.cfg.update(style="soggy-wombats",dry_plan="isolated.png",dry_width_m=8,
                        relief="scene.png",context="scene.png")
        files = self.run_map("landscape")
        self.assertEqual(list(files),["Map-A2-Whole.pdf"])
        self.assertEqual(files["Map-A2-Whole.pdf"]["page_mm"],[594,420])

    def test_integrated_surface(self):
        generate(self.root/"mesh")
        files = self.run_map("surface",surface=True)
        self.assertEqual(len(files),2)
        self.assertTrue((self.root/"surface/model.glb").is_file())
        for sheet in files.values():
            self.assertEqual(len(sheet["sections"]),3)
            self.assertEqual(sheet["sections"][0]["axis"],0)

    def test_reject(self):
        self.layers()
        for edits in [dict(style="unknown"),dict(north="unknown"),dict(sections=[]),
                      dict(bounds_m=[0,0,24,8]),dict(entrance={"feature":"lake"})]:
            self.recipe.write_text(json.dumps({**self.cfg,**edits}))
            with self.assertRaises(ValueError):
                load(self.recipe)
        with self.assertRaises(ValueError):
            denominator(150,100)

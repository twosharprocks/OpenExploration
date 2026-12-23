import contextlib
import io
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from caveflow.__main__ import main, inventory
from caveflow.survey import solve, register, vector
from caveflow.model import read_ply
from caveflow.start import command
from examples.floor import generate

EX = Path(__file__).resolve().parents[1]/"examples"


class Workflow(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)

    def run_cli(self,*args):
        with patch.object(sys,"argv",["caveflow",*map(str,args)]), contextlib.redirect_stdout(io.StringIO()):
            return main()

    def reject(self,*args):
        with self.assertRaises(SystemExit),contextlib.redirect_stderr(io.StringIO()):
            self.run_cli(*args)

    def test_survey(self):
        p,e,n,info=solve(EX/"shots.csv",.1)
        self.assertEqual(len(n),11)
        self.assertEqual(info["cycles"],1)
        self.assertAlmostEqual(next(iter(info["raw_cycle_misclosures_m"].values())),.032668,5)
        np.testing.assert_allclose(p[n.index("G"),2]-p[n.index("D"),2],-9,atol=1e-9)
        self.assertEqual(self.run_cli("survey",EX/"shots.csv",self.dir/"bad","--limit",.001),2)
        self.assertEqual(json.loads((self.dir/"bad/run.json").read_text())["status"],"REVIEW")

    def test_entrance(self):
        f = self.dir/"entrance.json"
        out = self.dir/"with-gps"
        args = ("survey",EX/"shots.csv",out,"--limit",.1,"--entrance-gps",f)
        fix = dict(source="synthetic",feature="entrance",datum="WGS84",latitude=-1.23456,longitude=2.34567)
        for edit in [dict(feature="lake"),dict(source=""),dict(latitude=True),dict(longitude=181),dict(latitude=float("nan"))]:
            f.write_text(json.dumps({**fix,**edit}))
            self.reject(*args)
            self.assertFalse(out.exists())
        f.write_text(json.dumps(fix))
        self.assertEqual(self.run_cli(*args),0)
        result = json.loads((out/"run.json").read_text())
        self.assertEqual(result["entrance_label"], "Entrance approx.  -1.2346°, 2.3457°")

    def test_no_false_ties(self):
        p=self.dir/"disjoint.csv"
        p.write_text("from,to,length_m,bearing_deg,inclination_deg\nA,B,1,0,0\nC,D,1,0,0\n")
        with self.assertRaisesRegex(ValueError,"2 disconnected"):
            solve(p,1)

    def test_reviewed_alias(self):
        p=self.dir/"two.csv"
        p.write_text("from,to,length_m,bearing_deg,inclination_deg\nA,B,1,0,0\nC,D,1,0,0\n")
        alias=self.dir/"ties.csv"
        header="shot,endpoint,original,canonical,evidence\n"
        alias.write_text(header+"2,from,C,B,Survey sketch S1 shared bolt\n")
        xyz,_,names,info=solve(p,.05,alias)
        self.assertEqual(names,["A","B","D"])
        self.assertEqual(info["applied_aliases"][0]["original"],"C")
        np.testing.assert_allclose(xyz[-1],[0,2,0])
        for row in ("2,from,X,B,wrong","2,from,C,B,","3,from,C,B,missing"):
            alias.write_text(header+row+"\n")
            with self.assertRaises(ValueError):
                solve(p,.05,alias)

    def test_bad_observations(self):
        r=dict(length_m="1",bearing_deg="0",depth_from_m="0",depth_to_m="2")
        for bad in [r,dict(r,depth_to_m="nan"),dict(r,inclination_deg="0",depth_to_m="1")]:
            with self.assertRaises(ValueError):
                vector(bad)

    def test_controls(self):
        xyz=np.array([[1.,2.,-1.]])
        moved,info=register(xyz,EX/"controls.csv",.001,True)
        np.testing.assert_allclose(moved,[[-2,5,-1]],atol=1e-8)
        self.assertAlmostEqual(info["scale"],2)
        with self.assertRaisesRegex(ValueError,"rejected"):
            register(xyz,EX/"controls.csv",.001,False)
        p=self.dir/"shift.csv"
        p.write_text((EX/"controls.csv").read_text().replace("-4,7,3","-4,7,4"))
        with self.assertRaisesRegex(ValueError,"rejected"):
            register(xyz,p,.01,True)

    def test_repeated_controls(self):
        p=self.dir/"repeat.csv"
        p.write_text((EX/"controls.csv").read_text().replace("Rock6","Rock5"))
        with self.assertRaisesRegex(ValueError,"distinct"):
            register(np.zeros((1,3)),p,1,True)

    def test_inventory(self):
        raw,manifest=self.dir/"raw",self.dir/"inventory.json"
        raw.mkdir()
        (raw/"photo").write_bytes(b"abc")
        self.reject("inventory",raw,raw/"nested")
        self.run_cli("inventory",raw,manifest)
        self.run_cli("verify",raw,manifest)
        (raw/"photo").write_bytes(b"xyz")
        self.reject("verify",raw,manifest)
        self.reject("inventory",raw,manifest)

    def test_inventory_normalises_directory_spelling(self):
        root = self.dir / "survey"
        (root / "child").mkdir(parents=True)
        (root / "frame").write_bytes(b"plate")
        self.assertEqual(inventory(root / "child" / ".."), inventory(root.resolve()))

    def test_inventory_refuses_links(self):
        root = self.dir / "raw"
        root.mkdir()
        target = root / "frame"
        target.write_bytes(b"plate")
        with patch.object(Path, "is_symlink", lambda p: p == root):
            with self.assertRaisesRegex(ValueError, "link"):
                inventory(root)
            self.reject("inventory", root, self.dir / "listing.json")
        resolved_target = target.resolve()
        with patch.object(Path, "is_symlink", lambda p: p == resolved_target):
            with self.assertRaisesRegex(ValueError, "links"):
                inventory(root)

    def test_mesh_export(self):
        generate(self.dir/"raw")
        p=self.dir/"raw/floor.ply"
        out=self.dir/"proof"
        xyz,rgb,faces=read_ply(p)
        self.assertEqual(len(faces),18674)
        self.reject("surface",p,out)
        self.run_cli("surface",p,out,"--metres-z-up")
        self.assertTrue((out/"map.pdf").read_bytes().startswith(b"%PDF"))
        content=(out/"model.glb").read_bytes()
        magic,version,size,length=struct.unpack("<4sIII",content[:16])
        self.assertEqual((magic,version,size),(b"glTF",2,len(content)))
        doc=json.loads(content[20:20+length])
        self.assertEqual(doc["accessors"][0]["count"],len(xyz))
        self.assertEqual(doc["accessors"][2]["count"],3*len(faces))
        buf=content[28+length:]
        np.testing.assert_allclose(np.frombuffer(buf,"<f4",len(xyz)*3).reshape(-1,3),
                                   xyz[:,[0,2,1]]*[1,1,-1],atol=1e-5)
        self.assertEqual(inventory(out)["model.glb"],json.loads((out/"run.json").read_bytes())["outputs"]["model.glb"])
        self.reject("surface",p,out,"--metres-z-up")

    def test_binary_cloud(self):
        p=self.dir/"tile.ply"
        header=b"ply\nformat binary_little_endian 1.0\nelement vertex 1\nproperty float x\nproperty float y\nproperty float z\nend_header\n"
        p.write_bytes(header+struct.pack("<fff",1,2,3))
        self.run_cli("surface",p,self.dir/"point","--metres-z-up")
        p.write_bytes(header)
        with self.assertRaises(ValueError):
            read_ply(p)

    def test_prompt(self):
        prompts=iter(["1","example.csv","demo","Test",".1"])
        self.assertEqual(command(lambda _: next(prompts))[3:],
                         ["survey","example.csv","demo","--title","Test","--limit",".1"])


if __name__=="__main__":
    unittest.main()

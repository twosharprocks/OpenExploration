"""Deterministic local camera geometry and original photo evidence."""
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image, ImageDraw

from caveflow import photopoint as pp, matching
from caveflow.__main__ import sha


class Photos(unittest.TestCase):
    def setUp(self):
        self.data=[matching.sample(False),matching.sample(True)]
        self.group=pp.practice(self.data[1])
        self.xyz=self.data[1].scene.xyz[self.data[1].anchors[1]]
        self.uv={n:f.project(self.xyz) for n,f in self.group.frames.items()}

    def test_all_lenses(self):
        xy=np.array([.42,-.31])
        for model,params in enumerate(((700,400,300),(700,710,400,300),(700,400,300,-.06),
                                      (700,400,300,-.08,.03),(700,710,400,300,-.08,.02,.001,-.003),
                                      (700,710,400,300,-.02,.01,.0001,.0002))):
            lens=pp.Lens((800,600),model,params)
            for q in (xy,[0,0]):
                v=lens.ray(lens.pixel(q))
                np.testing.assert_allclose(v[:2]/v[2],q,atol=1e-9)
            with self.assertRaises(ValueError):
                lens.ray([800,200])
        with self.assertRaises(ValueError):
            pp.Lens((800,600),1,(700,0,400,300))

    def test_opencv_consistency(self):
        try:
            import cv2
        except ImportError:
            self.skipTest("OpenCV comparison needs camera extras")
        k=np.array([[510.,0,320],[0,501.,240],[0,0,1]])
        zero=np.zeros(3)
        xyz=np.array([[[-.46,.28,1.],[.36,-.23,.9],[.15,.21,1.]]])
        for model,project in ((4,cv2.projectPoints),(5,cv2.fisheye.projectPoints)):
            distortion=np.array([-.07,.03,.003,-.001])
            expected=project(xyz,zero,zero,k,distortion)[0].reshape(-1,2)
            lens=pp.Lens((640,480),model,(510,501,320,240,*distortion))
            for q,pixel in zip(xyz[0],expected):
                np.testing.assert_allclose(lens.pixel(q[:2]/q[2]),pixel,atol=1e-8)
                np.testing.assert_allclose(lens.ray(pixel),q/np.linalg.norm(q),atol=1e-8)

    def test_depth_and_holdout(self):
        frames=self.group.frames
        pair=dict(list(self.uv.items())[:2])
        self.assertFalse(pp.solve(frames,pair)["passed"])
        with self.assertRaises(ValueError):
            self.group.mark(pair)
        result=pp.solve(frames,self.uv)
        np.testing.assert_allclose(result["xyz"],self.xyz,atol=1e-10)
        self.assertTrue(result["passed"])
        self.uv["View 4"]+=[9.,-3.]
        bad=pp.solve(frames,self.uv)
        self.assertFalse(bad["passed"])
        self.assertAlmostEqual(bad["held_out_px"]["View 4"],np.sqrt(90.))

    def test_degenerate(self):
        frames=self.group.frames
        with self.assertRaisesRegex(ValueError,"parallax"):
            pp.solve(frames,{n:[720,480] for n in frames})
        with self.assertRaisesRegex(ValueError,"different camera"):
            pp.solve({"a":frames["View 1"],"b":frames["View 1"]},{"a":[500,300],"b":[300,340]})
        with self.assertRaisesRegex(ValueError,"behind"):
            pp.solve(frames,{"View 1":[420,480],"View 3":[900,480]})
        with self.assertRaises(ValueError):
            pp.solve(frames,{"View 1":[np.nan,480],"View 3":[900,480]})

    def test_replay_and_export(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            pairs=[]
            for ds in self.data:
                ds.photos=pp.practice(ds)
            for j,label in enumerate("ABCDEF"):
                row=dict(id=label,role="fit" if j<3 else "check")
                for ds,key in zip(self.data,("fixed","moving")):
                    v=ds.scene.xyz[ds.anchors[j]]
                    row[key]=ds.photos.mark({n:f.project(v) for n,f in ds.photos.frames.items()})
                pairs.append(row)
            saved=matching.draft(self.data,pairs,.1,False)
            out=matching.save(root,self.data,pairs,.1,False,saved)
            receipt=json.loads((out/"alignment.json").read_bytes())
            self.assertEqual(len(receipt["transformed_photo_points_m"]),6)
            self.assertAlmostEqual(receipt["fit"]["peak_m"],.0110313,places=6)
            self.assertEqual(saved,matching.restore(self.data,out/"matches.json"))
            saved["pairs"][0]["moving"]["photo"]["result"]["xyz"][0]+=2
            (root/"changed.json").write_text(json.dumps(saved))
            with self.assertRaises(ValueError):
                matching.restore(self.data,root/"changed.json")

    def fixture(self,root):
        # Pixel positions are computed independently from a known stereo baseline.
        raw=root/"photos"
        raw.mkdir()
        model=root/"models"/"0"
        model.mkdir(parents=True)
        (model/"cameras.bin").write_bytes(struct.pack("<QIIQQ4d",1,1,1,640,480,500,500,320,240))
        xyz=[[0,0,5],[1,2,3],[4,2,3]]
        ply=root/"0.ply"
        ply.write_text("ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\n"
                       "property float z\nend_header\n0 0 5\n1 2 3\n4 2 3\n")
        with (model/"points3D.bin").open("wb") as f:
            f.write(struct.pack("<Q",3))
            for i,pos in enumerate(xyz):
                f.write(struct.pack("<Q3d3xdQ",i+1,*pos,0.,0))
        marks={}
        hashes={}
        with (model/"images.bin").open("wb") as f:
            f.write(struct.pack("<Q",3))
            for i,x in enumerate([-1,0,1]):
                name=f"original {i}.jpg"
                marks[name]=[320-x*100,240]
                img=Image.new("RGB",(640,480))
                ImageDraw.Draw(img).point(marks[name],fill="white")
                img.save(raw/name,quality=97)
                hashes[name]=sha(raw/name)
                f.write(struct.pack("<I7dI",i+1,1,0,0,0,-x,0,0,1)+name.encode()+bytes(9))
        (root/"run.json").write_text(json.dumps(dict(components={ply.name:sha(ply)},images=hashes)))
        return ply,model,raw,marks

    def test_originals(self):
        with TemporaryDirectory() as d:
            ply,folder,root,marks=self.fixture(Path(d).resolve())
            group=pp.registered(ply,folder,root)
            for name in marks:
                self.assertEqual(group.original(name).size,(640,480))
            np.testing.assert_allclose(group.position(group.mark(marks)["photo"]),[0,0,5],atol=1e-10)
            group.verify(marks)
            (root/"original 1.jpg").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError,"Photo changed"):
                group.original("original 1.jpg")
            with self.assertRaisesRegex(ValueError,"photograph"):
                group.verify(marks)
            (folder/"cameras.bin").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError,"Camera"):
                group.verify([])

    def test_mixed_components(self):
        with TemporaryDirectory() as d:
            ply,folder,root,_=self.fixture(Path(d).resolve())
            raw=(folder/"points3D.bin").read_bytes()
            (folder/"points3D.bin").write_bytes(raw[:16]+struct.pack("<d",20)+raw[24:])
            with self.assertRaisesRegex(ValueError,"sparse coordinates"):
                pp.registered(ply,folder,root)

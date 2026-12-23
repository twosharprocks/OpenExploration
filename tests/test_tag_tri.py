"""Synthetic calibration checks. No camera, field records or external executables."""
from copy import deepcopy
import csv
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import numpy as np

from caveflow import matching, photopoint as pp, tags, tag_tri as tri
from caveflow.__main__ import main

try:
    tri.opencv()
    enabled=True
except ValueError:
    enabled=False


def fixture(root):
    group,_=tri.practice()
    raw=root/"photos"
    raw.mkdir()
    ply=root/"result"/"0.ply"
    ply.parent.mkdir()
    folder=root/"work"/"models"/"0"
    folder.mkdir(parents=True)
    ply.write_text("ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\n"
                   "property float z\nend_header\n0 0 5\n1 2 3\n4 2 3\n")
    (folder/"cameras.bin").write_bytes(struct.pack("<QIIQQ4d",1,1,1,1280,720,1000,1000,640,360))
    with (folder/"points3D.bin").open("wb") as f:
        f.write(struct.pack("<Q",3))
        for i,pos in enumerate([[0,0,5],[1,2,3],[4,2,3]]):
            f.write(struct.pack("<Q3d3xdQ",i+1,*pos,0.,0))
    hashes={}
    with (folder/"images.bin").open("wb") as f:
        f.write(struct.pack("<Q",len(group.frames)))
        for i,(key,frame) in enumerate(group.frames.items()):
            name=key+".png"
            group.original(key).save(raw/name)
            hashes[name]=pp.sha(raw/name)
            f.write(struct.pack("<I7dI",i+1,1,0,0,0,*(-frame.centre),1)+name.encode()+bytes(9))
    (ply.parent/"run.json").write_text(json.dumps(dict(components={ply.name:pp.sha(ply)},images=hashes)))
    reg=root/"registry.csv"
    log=root/"log.csv"
    with reg.open("w",newline="") as r, log.open("w",newline="") as l:
        a,b=csv.writer(r),csv.writer(l)
        a.writerow(tags.FIELDS)
        b.writerow(tags.LOG)
        for k in tags.IDS:
            dims=[64,64,.2,"2026-01-01"] if k!=2 else [""]*4
            a.writerow([tags.label(k),tags.FAMILY,k,100,64,*dims,""])
            state="fixed" if k<=2 else "moved"
            b.writerow(["example",tags.label(k),"10:00","site","photo",state,"11:00","",""])
    return ply,folder,raw,reg,log


class Geometry(unittest.TestCase):
    def test_distorted_diagonal(self):
        lens=pp.Lens((2000,1500),4,(900.,920.,1000.,750.,.2,-.05,.01,-.02))
        c=np.array([.6,.15,1])
        a,b=np.array([.1,0,.1]),np.array([0,.14,0])
        points=[c-a-b,c+a-b,c+a+b,c-a+b]
        uv=[lens.pixel(p[:2]/p[2]) for p in points]
        np.testing.assert_allclose(tri.centre(lens,uv),lens.pixel(c[:2]),atol=1e-5)
        self.assertGreater(np.linalg.norm(np.mean(uv,axis=0)-lens.pixel(c[:2])),1)

    def test_comparisons(self):
        rows={n:dict(m_per_unit=s,status="Measured") for n,s in enumerate([2,2.2])}
        self.assertAlmostEqual(tri.compare(rows,False),2.1)
        self.assertTrue(all(q["status"]=="Review scale" for q in rows.values()))
        self.assertAlmostEqual(rows[1]["vs_others_pct"],10.)
        self.assertNotIn("size_error_pct",rows[0])
        self.assertIsNone(tri.compare({},True))


@unittest.skipUnless(enabled,"Install the tags extra")
class Check(unittest.TestCase):
    def test_scale_screen(self):
        _,doc=tri.practice()
        a,b,c=[doc["plates"][tags.label(i)] for i in (1,2,3)]
        self.assertEqual([x["status"] for x in (a,b,c)],["Measured","Measured","Review scale"])
        np.testing.assert_allclose(a["fits"][0]["xyz"],[-.13,0,.5],atol=.0001)
        self.assertAlmostEqual(doc["median_m_per_unit"],1,delta=.005)
        self.assertAlmostEqual(c["size_error_pct"],25,delta=.5)
        self.assertAlmostEqual(c["vs_others_pct"],-20,delta=.5)
        with self.assertRaises(ValueError):
            tri.transfer(doc,"OE-001")

    def test_binary_registration_cli_and_control(self):
        with TemporaryDirectory() as d:
            root=Path(d).resolve()
            ply,folder,raw,reg,log=fixture(root)
            args=["tags","triangulate",str(ply),str(root/"check"),"--photos",str(raw),
                  "--component",str(folder),"--registry",str(reg),"--log",str(log),"--deployment","example"]
            self.assertEqual(main(args),0)
            doc=json.loads((root/"check"/"tag-review.json").read_bytes())
            self.assertEqual([doc["plates"][tags.label(i)]["status"] for i in (1,2,3)],
                             ["Measured","Tie only","Identity only"])
            with self.assertRaises(ValueError):
                tri.transfer(doc,"OE-003")
            group=pp.registered(ply,folder,raw)
            marks,plate=tri.transfer(doc,"OE-001")
            point=group.mark(marks,plate=plate)
            np.testing.assert_allclose(group.position(point["photo"]),[-.13,0,.5],atol=.0001)
            ds=SimpleNamespace(photos=group,scene=None)
            pair=dict(fixed=point,moving=deepcopy(point),id="OE-001",role="check")
            matching.controls((ds,ds),[pair])
            with self.assertRaisesRegex(ValueError,"only one"):
                matching.controls((ds,ds),[pair,pair])
            pair["moving"]["photo"]["plate"]["deployment"]="other"
            with self.assertRaisesRegex(ValueError,"deployment"):
                matching.controls((ds,ds),[pair])
            plate["corners"][next(iter(marks))][0][0]+=6
            with self.assertRaisesRegex(ValueError,"centre"):
                group.mark(marks,plate=plate)
            with self.assertRaisesRegex(ValueError,"deployment"):
                tri.review(group,reg,log,"other",False)
            def change(i,n):
                if i==n//2:
                    reg.write_bytes(reg.read_bytes()+b"\n")
            with self.assertRaisesRegex(ValueError,"records changed"):
                tri.review(group,reg,log,"example",False,change)
            (raw/"Example 1.png").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError,"changed"):
                tri.review(group,reg,log,"example",False)

    def test_damaged_corner_and_weak_depth(self):
        group,doc=tri.practice()
        q=doc["plates"]["OE-001"]
        views=deepcopy(q["views"])
        views["Example 1"]["corners"][0][1]+=14
        with self.assertRaisesRegex(ValueError,"Inconsistent"):
            tri.reconstruct(group.frames,dict(views=views),("nominal_only",))
        for f in group.frames.values():
            f.centre*=.001
        # A pure change of coordinate units leaves the angles intact.
        res=dict(views=deepcopy(q["views"]))
        tri.reconstruct(group.frames,res,("measured",64,64,.1,64))
        self.assertAlmostEqual(res["m_per_unit"],1000,delta=5)
        for name,f in group.frames.items():
            res["views"][name]["pixel"]=f.project([-.13,0,.5])
        with self.assertRaisesRegex(ValueError,"parallax"):
            tri.reconstruct(group.frames,dict(views=res["views"]),("nominal_only",))

    def test_unselected_views_also_checked(self):
        group,doc=tri.practice()
        frames={}
        views={}
        c=np.array([0.,0.,.5])
        for i in range(33):
            n=str(i)
            f=frames[n]=pp.Frame(group.frames["Example 1"].lens,np.eye(3),np.array([(i-16)*.01,0,0]))
            corners=[f.project(c+[x,y,0]) for x,y in ((-.032,-.032),(.032,-.032),(.032,.032),(-.032,.032))]
            views[n]=dict(pixel=f.project(c),corners=corners,min_side_px=128.)
        omitted,=views.keys()-set(tri.ranked(frames,views))
        views[omitted]["corners"][0][0]+=10
        with self.assertRaisesRegex(ValueError,"Additional"):
            tri.reconstruct(frames,dict(views=views),("nominal_only",))

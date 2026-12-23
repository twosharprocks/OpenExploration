"""Independent examples for manual control registration and keeping originals fixed."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from caveflow import matching as m, preview, survey, viewport
from caveflow.__main__ import sha


class Controls(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.data=[m.sample(False),m.sample(True)]
        self.pairs=[dict(id=label,role="fit" if i<3 else "check",fixed=dict(vertex=k),moving=dict(vertex=k))
                    for i,(label,k) in enumerate(zip(self.data[0].labels,self.data[0].anchors))]
        self.x=np.array([[0,0,0],[2,0,0],[0,2,0],[1,1,1],[0,-2,1],[1,0,-1]],float)

    def test_excluded_checks_do_not_estimate_rotation(self):
        r=m.assess(self.data,self.pairs,.1)
        self.assertTrue(r["passed"])
        self.assertAlmostEqual(r["max_check_m"],.0110313,places=6)
        self.assertGreater(min(r["before_m"]),.9)
        self.pairs[3]["moving"],self.pairs[4]["moving"]=self.pairs[4]["moving"],self.pairs[3]["moving"]
        bad=m.assess(self.data,self.pairs,.1)
        self.assertEqual(r["row_matrix"],bad["row_matrix"])
        self.assertFalse(bad["passed"])
        self.assertGreater(bad["max_check_m"],2)
        with self.assertRaises(ValueError):
            m.save(self.root,self.data,self.pairs,.1,False,m.draft(self.data,self.pairs,.1,False))

    def test_checks_required_and_threshold(self):
        self.assertFalse(m.assess(self.data,self.pairs[:3],.1)["passed"])
        self.assertFalse(m.assess(self.data,self.pairs[:4],.1)["passed"])
        self.assertFalse(m.assess(self.data,self.pairs,.001)["passed"])
        self.assertTrue(m.assess(self.data,self.pairs[:5],.1)["passed"])
        with self.assertRaises(ValueError):
            m.assess(self.data,self.pairs,float("nan"))
        with self.assertRaises(ValueError):
            m.assess(self.data,self.pairs,.1,True)

    def test_exact_station_and_uniform_scale(self):
        fixed=self.root/"survey"/"stations.csv"
        moving=self.root/"laser"/"cloud.ply"
        fixed.parent.mkdir()
        moving.parent.mkdir()
        expected=self.x@np.array([[0.,2,0],[-2,0,0],[0,0,2]])+[10,20,-6]
        fixed.write_text("station,x_m,y_m,z_m\n"+"".join(
            f"OE-{i:03},{x},{y},{z}\n" for i,(x,y,z) in enumerate(expected,1)))
        moving.write_text("ply\nformat ascii 1.0\nelement vertex 6\nproperty float x\n"
                          "property float y\nproperty float z\nend_header\n"+
                          "".join(f"{x} {y} {z}\n" for x,y,z in self.x))
        data=[m.load((p.name,"file",p,None)) for p in (fixed,moving)]
        pairs=[dict(id=label,role="fit" if i<3 else "check",fixed=dict(vertex=i),moving=dict(vertex=i))
               for i,label in enumerate(data[0].labels)]
        self.assertEqual(data[0].labels[0],"OE-001")
        with self.assertRaises(ValueError):
            m.assess(data,pairs,.01,False)
        r=m.assess(data,pairs,.01,True)
        self.assertTrue(r["passed"])
        self.assertIsNone(r["before_m"])
        np.testing.assert_allclose(m.corrected(self.x,r),expected)
        self.assertAlmostEqual(r["scale"],2.)
        approved=m.draft(data,pairs,.01,True)
        copy=m.save(self.root,data,pairs,.01,True,approved)
        np.testing.assert_allclose(preview.read_export(copy/"aligned.glb").xyz,expected)
        np.testing.assert_allclose(survey.register(self.x,copy/"controls.csv",.01,True)[0],expected)
        moving.write_text("new file")
        with self.assertRaisesRegex(ValueError,"Source changed"):
            m.save(self.root,data,pairs,.01,True,approved)

    def test_snapshot_roundtrip_and_stale_approval(self):
        fixed,moving=(d.scene.xyz.copy() for d in self.data)
        draft=m.save(self.root,self.data,self.pairs,.1,False)
        self.assertFalse((draft/"alignment.json").exists())
        accepted=m.restore(self.data,draft/"matches.json")
        with self.assertRaises(ValueError):
            m.restore(self.data[::-1],draft/"matches.json")
        folder=m.save(self.root,self.data,self.pairs,.1,False,accepted)
        np.testing.assert_array_equal(self.data[0].scene.xyz,fixed)
        np.testing.assert_array_equal(self.data[1].scene.xyz,moving)
        receipt=json.loads((folder/"alignment.json").read_bytes())
        self.assertLessEqual(max(receipt["export_residuals_m"].values()),.1)
        for name,digest in receipt["outputs"].items():
            self.assertEqual(sha(folder/name),digest)
        self.pairs[-1]["id"]="Other"
        with self.assertRaises(ValueError):
            m.save(self.root,self.data,self.pairs,.1,False,accepted)
        with self.assertRaises(ValueError):
            m.save(self.root,self.data,self.pairs,.1,False,protected=[self.root])

    def test_reject_degenerate_or_duplicate(self):
        for j in range(3):
            self.pairs[j]["fixed"]={"vertex":j}
            self.data[0].scene.xyz[j]=[j,0,0]
        with self.assertRaisesRegex(ValueError,"collinear"):
            m.assess(self.data,self.pairs,.1)
        self.pairs[2]["fixed"]={"vertex":0}
        with self.assertRaisesRegex(ValueError,"Repeated"):
            m.assess(self.data,self.pairs,.1)
        self.pairs[1]["id"]="=1+1"
        with self.assertRaises(ValueError):
            m.controls(self.data,self.pairs)

    def test_frontmost_triangle_and_cutaway(self):
        xy=np.array([[-1,-1],[1,-1],[0,1]],float)
        xyz=np.column_stack((np.vstack((xy,xy)),np.repeat([1.,-1.],3)))
        scene=preview.Scene(xyz,faces=np.arange(6).reshape(2,3))
        data=m.Dataset(scene,"rock","file",(),())
        for trim,z in [(0,1),(50,-1)]:
            view=viewport.View(yaw=0,pitch=90,trim=trim,cameras=False)
            mark=m.pick(data,view,(200,200),(100,100))
            np.testing.assert_allclose(m.position(data,mark),[0,0,z])
            with self.assertRaises(ValueError):
                m.pick(data,view,(200,200),(12,15))
        with self.assertRaises(ValueError):
            m.position(data,dict(face=0,weights=[1,-1,1]))

    def test_cloud_snap_and_raven_protection(self):
        a=m.Dataset(preview.Scene(np.array([[0.,0.,0.],[0.,0.,1.],[1.,1.,1.]])),"local","audit",(),("A",))
        v=viewport.View(yaw=0,pitch=90,cameras=False)
        xy=viewport.transform(a.scene,v,(150,150))[0](a.scene.xyz)[0,:2]
        self.assertEqual(m.pick(a,v,(150,150),xy)["vertex"],1)
        with self.assertRaises(ValueError):
            m.pick(a,v,(150,150),(75,75))
        b=m.Dataset(preview.Scene(self.x),"other","file",(),("B",))
        with self.assertRaisesRegex(ValueError,"Raven"):
            m.assess([b,a],[],.1)
        with self.assertRaisesRegex(ValueError,"distinct"):
            m.assess([b,b],[],.1)
        with self.assertRaisesRegex(ValueError,"practice"):
            m.assess([b,self.data[1]],[],.1)

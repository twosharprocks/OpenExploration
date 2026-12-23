"""Synthetic checks for preview transforms, diagnostics and topology."""
from pathlib import Path
import struct
import tempfile
import unittest
import numpy as np

from caveflow import model, preview, viewport


class Preview(unittest.TestCase):
    def test_project_camera_and_transform(self):
        c,look=preview.camera((1,0,0,0,-1,2,-3))
        np.testing.assert_allclose(c,[1,-2,3])
        np.testing.assert_allclose(look,[0,0,1])
        c,look=preview.camera((2**-.5,0,2**-.5,0,3,0,0))
        np.testing.assert_allclose(c,[0,0,-3],atol=1e-7)
        np.testing.assert_allclose(look,[-1,0,0],atol=1e-7)
        with self.assertRaises(ValueError):
            preview.camera((0,0,0,0,1,2,3))

    def test_landmark_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"points3D.bin"
            packet=struct.pack("<QQ3d3BdQ",1,321,3,4,5,1,2,3,.45,2)
            path.write_bytes(packet)
            with self.assertRaises(ValueError):
                preview.residuals(path)
            path.write_bytes(packet+bytes(16))
            xyz,errors,ids=preview.residuals(path)
            self.assertEqual((xyz.tolist(),errors.tolist(),ids.tolist()),([[3,4,5]],[.45],[321]))

    def test_export_roundtrip(self):
        xyz=np.array([[2,8,-2],[1,3,-5],[3,3,1],[7,-1,0]],float)
        rgb=np.array([[0,244,11],[75,222,20],[1,2,255],[13,9,4]],"u1")
        with tempfile.TemporaryDirectory() as tmp:
            for mode,indices in [(0,None),(1,np.array([[3,1],[0,1]])),(4,np.array([[0,1,2]]))]:
                f=Path(tmp)/f"sample-{mode}.glb"
                model.glb(f,xyz,rgb,indices,mode)
                scene=preview.read_export(f)
                np.testing.assert_allclose(scene.xyz,xyz)
                np.testing.assert_array_equal(scene.rgb,rgb)
                if mode:
                    np.testing.assert_array_equal(scene.faces if mode==4 else scene.lines,indices)

    def test_edges_and_projected_holes(self):
        edges=viewport.boundaries(np.array([[0,1,2],[2,1,3]]))
        self.assertEqual(edges.tolist(),[[0,1],[0,2],[1,3],[2,3]])
        from PIL import Image
        img=Image.new("RGB",(120,120),viewport.BG)
        viewport.support(img,np.array([[60,18,0],[18,60,0],[60,102,0],[102,60,0]]),1)
        self.assertNotEqual(img.getpixel((60,60)),viewport.BG)
        self.assertEqual(img.getpixel((3,3)),viewport.BG)

    def test_review_is_read_only(self):
        scene=preview.example()
        original=scene.xyz.copy()
        size=(440,320)
        for options in ({},{"trim":35},{"alignment":True},{"points":True,"gaps":True},{"gaps":True}):
            img,xy,scale=viewport.render(scene,viewport.View(**options),size)
            self.assertGreater(scale,0)
            self.assertEqual(xy.shape,(13,2))
            self.assertGreater((np.asarray(img)!=viewport.BG).sum(),1000)
        np.testing.assert_array_equal(original,scene.xyz)
        p=viewport.transform(scene,viewport.View(yaw=0,pitch=90),size)[0](np.eye(3))
        self.assertGreater(p[0,0],p[1,0])
        self.assertLess(p[1,1],p[0,1])

    def test_depth_and_clipping(self):
        for yaw,pitch in [(0,0),(14,35),(-38,-60),(0,90)]:
            rotation=viewport.basis(viewport.View(yaw=yaw,pitch=pitch))
            np.testing.assert_allclose(rotation@rotation.T,np.eye(3),atol=1e-14)
        scene=preview.Scene(np.array([[0.,0.,1.],[0.,0.,-1.]]),np.array([[239,0,0],[0,0,241]],"u1"))
        for trim,want in [(0,(239,0,0)),(10,(0,0,241))]:
            img,_,_=viewport.render(scene,viewport.View(yaw=0,pitch=90,trim=trim),(100,100))
            self.assertEqual(img.getpixel((50,50)),want)

    def test_bad_error_overlay(self):
        with self.assertRaises(ValueError):
            preview.Scene(np.eye(3),checks=np.eye(3),errors=np.array([0,np.nan,2])).validate()

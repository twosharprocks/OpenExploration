"""Image-only proposals with independent known camera motion."""
import unittest

import numpy as np
from PIL import Image

from caveflow import matching, photopoint as pp, photo_track as track


class Tracking(unittest.TestCase):
    def setUp(self):
        lens=pp.Lens((360,240),1,(300.,300.,180.,120.))
        self.a=pp.Frame(lens,np.eye(3),np.zeros(3))
        self.b=pp.Frame(lens,np.eye(3),np.array([.45,0.,0.]))
        self.uv=np.array([198.5,132.5])
        self.texture=np.random.default_rng(48).integers(20,180,(240,360),dtype="u1")
        self.photo=Image.fromarray(self.texture)

    def test_known_displacement_and_exposure(self):
        # Frontoparallel plane at Z=5, translation 0.45 along X.
        target=Image.fromarray((np.roll(self.texture,-27,1)*1.18+28).astype("u1"))
        c=track.suggest(self.a,self.b,self.photo,target,self.uv)
        np.testing.assert_allclose(c.xy,self.uv-[27,0],atol=.2)
        self.assertLess(c.roundtrip,.25)
        self.assertGreater(c.correlation,.96)
        self.assertEqual(self.a.centre.tolist(),[0.,0.,0.])

    def test_unobserved_and_flat(self):
        flat=Image.new("L",self.photo.size,120)
        for first,last in ((self.photo,flat),(flat,self.photo),(self.photo,self.photo.transpose(Image.Transpose.FLIP_TOP_BOTTOM))):
            with self.assertRaises(ValueError):
                track.suggest(self.a,self.b,first,last,self.uv)

    def test_repeated_pattern(self):
        pattern=Image.fromarray(np.tile(self.texture[:,:30],(1,12)))
        with self.assertRaisesRegex(ValueError,"similar"):
            track.suggest(self.a,self.b,pattern,pattern,self.uv)

    def test_bad_geometry(self):
        with self.assertRaisesRegex(ValueError,"translation"):
            track.suggest(self.a,self.a,self.photo,self.photo,self.uv)
        with self.assertRaisesRegex(ValueError,"size"):
            track.suggest(self.a,self.b,self.photo,self.photo.resize((150,150)),self.uv)
        with self.assertRaises(ValueError):
            track.suggest(self.a,self.b,self.photo,self.photo,[2.,120.])

    def test_distorted_camera_projection(self):
        x=np.array([[.3,-.6],[0.,0.],[.5,.12]])
        for model in (4,5):
            lens=pp.Lens((360,240),model,(208.,210.,180.,120.,.01,-.002,.001,.001))
            np.testing.assert_allclose(lens.pixel(x),[lens.pixel(q) for q in x])
            a=pp.Frame(lens,np.eye(3),np.zeros(3))
            b=pp.Frame(lens,np.eye(3),np.array([.4,-.3,.2]))
            xyz=np.array([1.1,.96,4.8])
            coords,_=track._curve(a,b,a.project(xyz),1)
            self.assertLess(np.linalg.norm(coords-b.project(xyz),axis=1).min(),1.)

    def test_confirmation_history(self):
        data=[matching.sample(False),matching.sample(True)]
        ds=data[1]
        g=ds.photos=pp.practice(ds)
        point=ds.scene.xyz[ds.anchors[0]]
        marks={k:f.project(point) for k,f in g.frames.items()}
        history={"View 2":dict(source="View 1",seed=list(marks["View 1"]),original=g.hashes["View 1"],
                                correlation=.9,roundtrip_px=.21)}
        p=dict(id="A",role="fit",moving=g.mark(marks,history),fixed=dict(vertex=1))
        saved=matching.draft(data,[p],.1,False)
        self.assertEqual(saved["pairs"][0]["moving"]["photo"]["confirmed"],history)
        history["View 2"]["original"]="incorrect"
        with self.assertRaises(ValueError):
            g.mark(marks,history)

"""Ranking is advisory, bounded and independent of measured registration points."""
from queue import SimpleQueue
from threading import Event
from unittest import TestCase
from unittest.mock import patch

from PIL import Image, ImageFilter
import numpy as np

from caveflow import matching, photopoint as pp, photo_rank as r, photo_track


class RankTests(TestCase):
    def setUp(self):
        lens = pp.Lens((320,240),1,(270,270,160,120))
        self.frames = {name:pp.Frame(lens,np.eye(3),np.array([x,0.,0.]))
                       for name,x in (("a",0.),("b",.16),("c",1.5),("d",1.61),("e",-1.2))}
        self.xyz = np.array([.0,.0,5.0])
        self.marks = {"a":[160.,120.]}

    def evidence(self,name,detail=.85,margin=1):
        point = self.frames[name].project(self.xyz)
        return r.Evidence(name,photo_track.Candidate(tuple(point),.95,.1),detail,margin)

    def test_depth_and_updated_baseline(self):
        found=[self.evidence(n) for n in "bcde"]
        first = r.rank(self.frames,self.marks,found)
        self.assertEqual(first[0].name,"d")
        self.assertEqual(first[-1].name,"b")
        self.assertEqual(set(self.marks),{"a"})
        self.marks["d"]=self.frames["d"].project(self.xyz)
        second = r.rank(self.frames,self.marks,found)
        self.assertEqual(second[0].name,"e")
        self.assertNotIn("d",[row.name for row in second])
        self.assertNotIn("e",[row.name for row in r.rank(self.frames,self.marks,found,{"e"})])

    def test_depth_threshold_precedes_texture(self):
        for key,angle in (("b",-1.2),("c",1.2),("d",2.5)):
            self.frames[key].centre[0] = 5*np.tan(np.radians(angle))
        found=[self.evidence("c"),self.evidence("d",.1,.1),self.evidence("b")]
        self.assertIn(r.rank(self.frames,self.marks,found)[0].name,("b","d"))
        self.marks["b"]=self.frames["b"].project(self.xyz)
        self.assertEqual(r.rank(self.frames,self.marks,found)[0].name,"d")
        self.assertEqual(r.rank(self.frames,self.marks,found,{"d"})[0].name,"c")

    def test_detail_and_margin(self):
        self.frames["b"]=self.frames["c"]
        rows=r.rank(self.frames,self.marks,[self.evidence("b",.1,.2),self.evidence("c")])
        self.assertEqual(rows[0].name,"c")
        im=Image.fromarray(np.random.default_rng(37).integers(0,255,(240,320),dtype="u1"))
        sharp=r.patch_quality(im,(100,100))
        self.assertGreater(sharp,r.patch_quality(im.filter(ImageFilter.GaussianBlur(4)),(100,100)))
        self.assertEqual(0,r.patch_quality(Image.new("L",im.size,255),(100,100)))

    def test_repeat_and_invisible(self):
        self.frames["b"]=self.frames["a"]
        self.assertEqual([],r.rank(self.frames,self.marks,[self.evidence("b")]))
        image=Image.new("L",(320,240))
        wrong=photo_track.Candidate((180.,120.),.99,.05)
        with patch.object(photo_track,"suggest",return_value=wrong):
            with self.assertRaisesRegex(ValueError,"forward"):
                r.inspect(self.frames,"a",self.marks["a"],image,"c",image)

    def test_order_spreads_near_duplicate_burst(self):
        self.frames["b"]=self.frames["c"]
        order=r.search_order(self.frames,"a",self.marks["a"],self.xyz[None])
        self.assertEqual(set(order),set("bcde"))
        self.assertIn("e",order[:2])
        self.assertEqual(len(set(order)),len(order))

    def scan(self,group,image,source,pixel,xyz,stop=None,exclude=()):
        events=SimpleQueue()
        r.scan(group,source,pixel,image,xyz,exclude,stop or Event(),events)
        result=[]
        while not events.empty():
            result.append(events.get())
        self.assertEqual(result.pop(),("done",source,None))
        return result

    def test_original_observation_and_exclusions(self):
        data=matching.sample(True)
        group=pp.practice(data)
        img=group.original("View 1")
        pixel=group.frames["View 1"].project(data.scene.xyz[data.anchors[1]])
        results=self.scan(group,img,"View 1",pixel,data.scene.xyz,exclude={"View 2"})
        self.assertEqual({row[1] for row in results},{"View 3","View 4"})
        for kind,n,e in results:
            self.assertEqual(kind,"checked")
            self.assertEqual(e.name,n)
            expected=group.frames[n].project(data.scene.xyz[data.anchors[1]])
            self.assertLess(np.linalg.norm(e.match.xy-expected),1.5)
        self.assertEqual(len(group.cache),0)

    def test_cap_stop_missing_and_edge(self):
        frames=dict(self.frames)
        frames.update({str(i):frames["c"] for i in range(30)})
        group=pp.Photos(frames,{})
        image=Image.new("L",(320,240))
        with patch.object(group,"original",side_effect=OSError("missing")) as read:
            results=self.scan(group,image,"a",[160.,120.],self.xyz[None])
            self.assertEqual(read.call_count,r.BATCH)
            self.assertTrue(all(k=="unavailable" for k,_,_ in results))
            stop=Event()
            stop.set()
            self.assertFalse(self.scan(group,image,"a",[160.,120.],self.xyz[None],stop))
            self.assertEqual(self.scan(group,image,"a",[4.,120.],self.xyz[None])[0][0],"edge")
            self.assertEqual(read.call_count,r.BATCH)

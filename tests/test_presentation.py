import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from caveflow import design, preview, tour, web_view
from caveflow.__main__ import main


class Presentation(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.model=tour.surface()
        self.d=dict(design.start(self.model),author="Explorer",title="Practice")

    def test_allowlist_and_no_overwrite(self):
        xyz=np.array([[1.,2,3],[5,6,7]])
        a=preview.Scene(xyz,note="secret",names=["sensitive"],cameras=xyz[:1])
        self.assertEqual(web_view.data(a),web_view.data(preview.Scene(xyz+100000)))
        path=web_view.export(a,self.root/"a.html","</script><script>secret title")
        text=path.read_text("utf8")
        self.assertIn("&lt;/script&gt;",text)
        self.assertNotIn("sensitive",text)
        self.assertNotIn("</script><script>",text)
        self.assertIn("connect-src 'none'",text)
        with self.assertRaises(FileExistsError):
            web_view.export(a,path)

    def test_demo_overlay_and_lines(self):
        xyz,edges,*_=tour.example()
        overlay=preview.Scene(xyz,lines=edges)
        self.assertTrue(web_view.data(self.model,overlay)["stations"])
        self.assertTrue(web_view.data(overlay)["lines"])
        with self.assertRaises(ValueError):
            web_view.data(self.model,preview.Scene(xyz+100,lines=edges))
        with self.assertRaises(ValueError):
            web_view.data(preview.Scene(xyz,faces=np.array([[0,1,-1]])))

    def test_draft_cannot_import_assets_or_change_geometry(self):
        for d in [dict(self.d,logo="outside"),dict(self.d,sections=[]),
                  dict(self.d,pins=[dict(en_m=[0,0],text="bad")]),
                  dict(self.d,sections=[dict(axis=1,at_m=99999)])]:
            with self.assertRaises(ValueError):
                design.validate(self.model,d)
        self.model.xyz[0,0]+=1
        with self.assertRaises(ValueError):
            design.validate(self.model,self.d)

    def test_model_checks(self):
        s=preview.Scene(np.eye(3),faces=np.array([[0,1,2]]))
        self.assertEqual(design.audit(s)["boundary_edges"],3)
        s.faces=np.tile(s.faces,(3,1))
        self.assertEqual(design.audit(s)["edges_over_two_faces"],3)
        with self.assertRaises(ValueError):
            design.publish(self.model,self.d,self.root/"unsafe")
        self.assertFalse((self.root/"unsafe").exists())

    def test_cli_roundtrip(self):
        source=self.root/"hall.ply"
        tour.write_surface(source,self.model)
        self.assertEqual(main(["viewer",str(source),str(self.root/"a.html")]),0)
        model=preview.load(("Model","file",source,None))
        d=dict(design.start(model),author="Explorer",pins=[design.pin(model,10,2,"Bend")])
        path=self.root/"recipe.json"
        design.write(path,d)
        self.assertEqual(design.read(model,path),d)
        folder=self.root/"proof"
        self.assertEqual(main(["design",str(source),str(folder),"--recipe",str(path),
                               "--metres-z-up-north"]),0)
        meta=json.loads((folder/"proof.json").read_bytes())
        self.assertEqual(len(meta["files"]),2)
        for f in meta["files"]:
            self.assertTrue((folder/f).read_bytes().startswith(b"%PDF-"))
        self.assertGreater(meta["geometry"]["boundary_edges"],0)
        self.assertEqual(design.identity(model),meta["model"])

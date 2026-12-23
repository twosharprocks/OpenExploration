"""A reproducible visit to Lantern Hall."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from caveflow import tour, processing, project, preview
from caveflow.model import read_ply


class Tour(unittest.TestCase):
    def test_change_measurement(self):
        for bad,error,status in [(False,.04,"LOOP SCREEN PASSED"),(True,.26,"REVIEW")]:
            xyz,edges,names,info=tour.example(bad)
            self.assertEqual(tuple(names),tour.NAMES)
            self.assertEqual(info["status"],status)
            self.assertEqual(info["cycles"],1)
            self.assertAlmostEqual(max(info["raw_cycle_misclosures_m"].values()),error)
            np.testing.assert_allclose(xyz[0],[0,0,0])

    def test_distinct_boundaries_and_reference_frame(self):
        mesh=tour.surface()
        xyz=tour.example()[0]
        edges=np.sort(mesh.faces[:,[[0,1],[1,2],[2,0]]].reshape(-1,2),axis=1)
        unique,count=np.unique(edges,return_counts=True,axis=0)
        self.assertEqual(count.max(),2)
        graph={}
        for a,b in unique[count==1]:
            graph.setdefault(a,set()).add(b)
            graph.setdefault(b,set()).add(a)
        self.assertEqual(set(map(len,graph.values())),{2})
        visited=set()
        loops=0
        for v in graph:
            if v not in visited:
                loops+=1
                stack=[v]
                while stack:
                    j=stack.pop()
                    visited.add(j)
                    stack.extend(graph[j]-visited)
        self.assertEqual(loops,2)
        for station in xyz:
            d=np.linalg.norm(mesh.xyz[:,:2]-station[:2],axis=1)
            self.assertLess(d.min(),.35)
            self.assertLess(mesh.xyz[d.argmin(),2],station[2])

    def test_export_and_reopen(self):
        with TemporaryDirectory() as d:
            folder=Path(d).resolve()/"Demo visit"
            outputs=tour.build(folder)
            info=project.load(folder/"Project")
            state=processing.run(info)
            self.assertEqual(state["status"],"Complete")
            self.assertIn("Lantern Hall",state["options"]["title"])
            self.assertEqual(len(preview.catalog(info)),2)
            self.assertEqual(len(preview.read_export(outputs["survey"]/"model.glb").lines),9)
            surface=preview.read_export(outputs["surface"]/"model.glb")
            xyz,_,faces=read_ply(folder/"Surface"/"hall.ply")
            np.testing.assert_allclose(surface.xyz,xyz,atol=1e-5)
            np.testing.assert_array_equal(surface.faces,faces)
            with self.assertRaises(FileExistsError):
                tour.build(folder)

from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest
from unittest.mock import patch
from caveflow import launcher, doctor, project


def fake_system(*args):
    return {"version":"test","ready":True,"issues":[],"storage":{},
            "checks":{n:dict(ok=True,core=True,detail="test") for n in doctor.CORE}}


class Desktop(unittest.TestCase):
    def test_controls(self):
        try:
            import tkinter as tk
            from tkinter import filedialog
        except ImportError:
            self.skipTest("Tk unavailable")
        try:
            root=tk.Tk()
        except tk.TclError as e:
            self.skipTest(f"No desktop {e}")
        root.withdraw()
        self.addCleanup(root.destroy)
        errors=[]
        root.report_callback_exception=lambda _,exc,tb: errors.append(str(exc))
        def wait():
            end=monotonic()+5
            while ui.busy and monotonic()<end:
                root.update()
                sleep(.01)
            self.assertFalse(ui.busy)
            self.assertFalse(errors)
        with TemporaryDirectory() as tmp, patch.object(doctor,"diagnose",fake_system):
            home=Path(tmp).resolve()
            src=home/"survey"
            src.mkdir()
            (src/"shots.csv").write_text("from,to,length_m,bearing_deg\nA,B,1,90\n")
            ui=launcher.Launcher(root)
            ui.error=errors.append
            wait()
            ui.name.set("Practice cave")
            ui.parent.set(str(home))
            with patch.object(filedialog,"askdirectory",return_value=str(src)):
                ui.browse_add()
            ui.add_row(str(home/"b"))
            ui.rows[1][-1].invoke()
            self.assertEqual(len(ui.rows),1)
            ui.rows[0][1].set("Survey shots")
            ui.rows[0][1].event_generate("<<ComboboxSelected>>")
            ui.save()
            self.assertFalse(errors)
            self.assertEqual(ui.loaded["sources"][0]["kind"],"survey")
            ui.analyse(True)
            wait()
            self.assertIn("station identities",ui.reports["Plan"].get("1.0","end"))
            ui.export("Plan")
            folder=home/"Practice cave"
            reports=list(folder.glob("plan-*.json"))
            self.assertEqual(len(reports),1)
            original=reports[0].read_bytes()
            ui.new()
            with patch.object(filedialog,"askdirectory",return_value=str(folder)):
                ui.open_project()
            wait()
            self.assertEqual(ui.snapshot()[0][0],("survey",str(src),"unknown"))
            ui.threshold.set("4.5")
            ui.save()
            self.assertFalse(errors)
            self.assertEqual(project.load(folder)["revision"],2)
            self.assertEqual(original,reports[0].read_bytes())
            self.assertEqual([p.name for p in src.iterdir()],["shots.csv"])
            ui.show("Processing")
            wait()
            self.assertEqual(ui.guided.state["status"],"Ready")
            ui.guided.step.invoke()
            wait()
            self.assertEqual(ui.guided.state["done"],1)
            ui.set_project(project.load(folder))
            ui.show("Processing")
            wait()
            self.assertEqual(ui.guided.go.cget("text"),"Resume")
            ui.guided.go.invoke()
            ui.guided.pause.invoke()
            wait()
            self.assertEqual(ui.guided.state["done"],2)
            self.assertEqual(ui.guided.state["status"],"Paused")

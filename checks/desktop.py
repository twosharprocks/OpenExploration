"""Exercise the installed desktop and render a synthetic 3D review with real Tk."""
from pathlib import Path
import sys
import tempfile
import tkinter as tk
from time import monotonic,sleep
from unittest.mock import patch
from caveflow import launcher,doctor,project,processing


def system(*args):
    return dict(version="test",ready=True,issues=[],storage={},checks={
        k:dict(ok=True,core=k in doctor.CORE,detail="test") for k in doctor.CORE})


def check():
    root=tk.Tk()
    root.withdraw()
    problems=[]
    root.report_callback_exception=lambda _,exc,tb: problems.append(repr(exc))
    ui=launcher.Launcher(root)
    ui.error=problems.append
    v=ui.preview
    def wait():
        end=monotonic()+30
        root.update()
        while ui.busy or v.drawing or v.pending or ui.matching.job or ui.matching.drawing:
            if problems or monotonic()>end:
                raise RuntimeError(f"Desktop stalled {problems}")
            root.update()
            sleep(.015)
        if problems:
            raise RuntimeError(problems)
    try:
        wait()
        ui.show("3D preview")
        wait()
        if not v.saved or len(v.scene.names)!=13:
            raise RuntimeError("Missing 3D example")
        v.options["gaps"][0].invoke()
        v.locate()
        wait()
        if not v.view.gaps or not v.view.alignment or "camera 10" not in v.detail["text"]:
            raise RuntimeError("Unexpected diagnostics")
        v.preset(0,90)
        v.slider.set(25)
        v.adjust()
        wait()
        with tempfile.TemporaryDirectory() as temp:
            base=Path(temp).resolve()
            m=ui.matching
            with patch.object(m,"size",return_value=(470,300)):
                ui.show("Match points")
                wait()
                m.photo_buttons[1].invoke()
                tab=m.photo_window
                wait()
                from caveflow import tag_tri
                try:
                    tag_tri.opencv()
                except ValueError:
                    with patch("tkinter.messagebox.showinfo") as info:
                        tab.tag_button.invoke()
                        info.assert_called_once()
                else:
                    tab.tag_button.invoke()
                    review=tab.tag_window
                    deadline=monotonic()+25
                    while review.timer:
                        wait()
                        if monotonic()>deadline:
                            raise RuntimeError("Plate scan timed out")
                        sleep(.02)
                    wait()
                    if (len(review.rows.get_children())!=3 or review.views[0][1].image is None or
                            review.use["state"]!="disabled" or tab.marks or
                            review.report["plates"]["OE-003"]["status"]!="Review scale"):
                        raise RuntimeError("Synthetic plate check failed")
                    review.close()
                    wait()
                    print("Plate detection, review and practice isolation passed")
                for i in range(3):
                    tab.select(i)
                    pixel=tab.group.frames[tab.name].project(m.data[1].scene.xyz[m.data[1].anchors[0]])
                    if i==0:
                        tab.mark(pixel)
                        ranked=tab.ranking
                        deadline=monotonic()+20
                        while ranked.timer or ranked.worker:
                            wait()
                            if monotonic()>deadline:
                                raise RuntimeError("Photo search timed out")
                            sleep(.01)
                        if not ranked.active or not ranked.rows or len(tab.marks)!=1:
                            raise RuntimeError("Missing ranked alternatives or unreviewed mark")
                        chosen=ranked.rows[0].name
                        ranked.list.selection_set(str(tab.names.index(chosen)))
                        wait()
                        if tab.name!=chosen or not tab.candidate or len(tab.marks)!=1:
                            raise RuntimeError("Ranked row failed to open for review")
                        tab.skip.invoke()
                        if any(r.name==chosen for r in ranked.rows):
                            raise RuntimeError("Dismissed match still ranked")
                        tab.skip.invoke()
                        tab.auto.set(False)
                        tab.select(1)
                        if tab.candidate or ranked.active or ranked.rows:
                            raise RuntimeError("Manual mode offered a suggestion")
                        tab.auto.set(True)
                        print("Ranked alternatives, inspection and blind mode passed")
                    else:
                        if not tab.candidate or len(tab.marks)!=i or tab.use["state"]=="normal":
                            raise RuntimeError("Suggestion accepted without review or unavailable")
                        if i==1:
                            tab.skip.invoke()
                            if tab.candidate or len(tab.marks)!=1:
                                raise RuntimeError("Suggestion not dismissed")
                            tab.skip.invoke()
                        tab.confirm.invoke()
                        if tab.name not in tab.assisted:
                            raise RuntimeError("Missing confirmed mark")
                    if (tab.use["state"]=="normal")!=(i==2):
                        raise RuntimeError("Unexpected triangulation threshold")
                tab.mark(pixel+[14.,-10.])
                if tab.use["state"]!="disabled" or tab.name in tab.assisted or tab.ranking.active:
                    raise RuntimeError("Incorrect photo mark passed")
                tab.mark(pixel)
                tab.use.invoke()
                if "photo" not in m.pending[1]:
                    raise RuntimeError("Photo observation not transferred")
                if len(m.pending[1]["photo"]["confirmed"])!=1:
                    raise RuntimeError("Incorrect confirmation history")
                print("Photo suggestion, dismissal, confirmation and manual override passed")
                print("Photographic triangulation and bad pick rejection passed")
                for j in range(6):
                    for i,d in enumerate(m.data):
                        if j==0 and i==1:
                            continue
                        xy=m.projectors[i](d.scene.xyz[[d.anchors[j]]])[0,:2]
                        m.choose_mark(i,xy)
                if len(m.pairs)!=6 or not m.report["passed"] or m.accept_btn["state"]!="disabled":
                    raise RuntimeError("Unexpected control fit or acceptance before preview")
                m.review_btn.invoke()
                wait()
                if m.accept_btn["state"]!="normal":
                    raise RuntimeError("Expected a reviewed fit")
                with patch("tkinter.messagebox.askyesno",return_value=True), patch("tkinter.messagebox.showinfo"), patch("tkinter.filedialog.askdirectory",return_value=str(base)):
                    m.accept_btn.invoke()
                    wait()
                if not (m.last_folder/"aligned.glb").is_file() or not (m.last_folder/"alignment.json").is_file():
                    raise RuntimeError("Missing separate alignment export")
                m.review_btn.invoke()
                m.limit.set("0.001")
                m.review_btn.invoke()
                wait()
                if m.accept_btn["state"]!="disabled":
                    raise RuntimeError("Excess control error passed")
                print("Control preview, acceptance and rejection passed")
            raw=base/"raw"
            raw.mkdir()
            (raw/"shots.csv").write_text("from,to,length_m,bearing_deg,inclination_deg\nA,B,1,90,0\nB,C,2,0,0\n")
            data=project.save(project.make(base/"practice",[project.source("survey",raw)]))
            s=processing.run(data,action="run")
            if s["status"]!="Complete":
                raise RuntimeError(processing.describe(s))
            ui.set_project(data)
            ui.show("Processing")
            wait()
            ui.guided.table.selection_set("2")
            ui.guided.inspect3d.invoke()
            wait()
            if not v.saved or v.scene.lines is None or len(v.scene.lines)!=2:
                raise RuntimeError("Missing guided station lines")
            ui.show("Processing")
            wait()
            if ui.guided.state["status"]!="Complete":
                raise RuntimeError("Review changed a checkpoint")
        print(sys.platform,sys.version.split()[0],root.tk.call("info","patchlevel"),"desktop preview passed")
    finally:
        root.destroy()


if __name__=="__main__":
    with patch.object(doctor,"diagnose",system):
        check()

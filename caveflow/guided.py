"""Desktop controls for the same processing stages as the terminal."""
import os
from pathlib import Path
import subprocess
import sys
from threading import Event

from . import processing, pilots
from .launcher import DIM, FONT, INK, PAPER, TEAL, WARN, WHITE


class Guided:
    def __init__(self, app):
        self.app = app
        tk, ttk = app.tk, app.ttk
        view = app.views["Processing"]
        self.pending = Event()
        self.active = False
        self.can_pause = False
        self.state = None
        self.metric = tk.BooleanVar()
        self.limit = tk.StringVar(value="0.10")
        title = app.frame(view,PAPER)
        title.pack(fill="x",pady=(0,10))
        app.label(title,"Guided processing",16,INK,True).pack(side="left")
        self.new = app.button(title,"New run",self.restart)
        self.new.pack(side="right")
        self.refresh = app.button(title,"Refresh",self.load)
        self.refresh.pack(side="right",padx=8)
        self.setup=app.button(title,"Reconstruction…",self.configure,TEAL,WHITE)
        self.setup.pack(side="right")
        self.caption = app.label(title,"",10,DIM)
        self.caption.pack(side="right",padx=12)

        foot = app.frame(view,PAPER)
        foot.pack(side="bottom",fill="x",pady=(10,0))
        self.browse = app.button(foot,"Open results folder",self.open_folder)
        self.browse.pack(side="left")
        self.inspect3d=app.button(foot,"View in 3D",self.review,TEAL,WHITE)
        self.inspect3d.pack(side="left",padx=6)
        self.go = app.button(foot,"Run all",lambda:self.start("run"),TEAL,WHITE)
        self.go.pack(side="right")
        self.step = app.button(foot,"Run next stage",lambda:self.start("next"))
        self.step.pack(side="right",padx=8)
        self.pause = app.button(foot,"Pause after stage",self.stop)
        self.pause.pack(side="right")
        opts = app.frame(view,PAPER)
        opts.pack(side="bottom",fill="x",pady=(8,0))
        app.label(opts,"Survey limit (m)",10,INK,True).pack(side="left")
        self.value = ttk.Entry(opts,textvariable=self.limit,width=7,font=(FONT,10))
        self.value.pack(side="left",padx=10)
        self.confirm = tk.Checkbutton(opts,text="I confirm all PLY files use metres and Z up",
                       variable=self.metric,bg=PAPER,fg=INK,activebackground=PAPER,font=(FONT,10))
        self.confirm.pack(side="left",padx=10)
        panel = app.frame(view)
        panel.pack(fill="both",expand=True)
        head = app.frame(panel)
        head.pack(fill="x",padx=16,pady=(10,6))
        self.result = app.label(head,"",12,TEAL,True)
        self.result.pack(side="left")
        self.amount = app.label(head,"",10,INK,True)
        self.amount.pack(side="right")
        style=ttk.Style(app.root)
        style.configure("Flow.Horizontal.TProgressbar",background=TEAL,troughcolor="#e3edee",
                        lightcolor=TEAL,darkcolor=TEAL,borderwidth=0,thickness=7)
        self.bar = ttk.Progressbar(panel,style="Flow.Horizontal.TProgressbar")
        self.bar.pack(fill="x",padx=17,pady=(0,9))
        self.detail = tk.Text(panel,relief="flat",bg="#eef6f4",fg=INK,font=(FONT,10),
                              wrap="word",height=4,width=10,padx=12,pady=8,spacing3=2)
        self.detail.pack(side="bottom",fill="x",padx=16,pady=(6,10))
        self.selection = app.label(panel,"Validation",10,TEAL,True)
        self.selection.pack(side="bottom",fill="x",padx=16,pady=(5,0))
        box=app.frame(panel)
        box.pack(fill="both",expand=True,padx=16)
        style.configure("Flow.Treeview",rowheight=int(32*max(1,app.root.winfo_fpixels("1i")/96)),
                        font=(FONT,10),foreground=INK,fieldbackground=WHITE,background=WHITE,borderwidth=0)
        style.configure("Flow.Treeview.Heading",background=PAPER,font=(FONT,10,"bold"),foreground=INK)
        style.map("Flow.Treeview",background=[("selected","#cceee5")],foreground=[("selected",INK)])
        scroll=ttk.Scrollbar(box)
        scroll.pack(side="right",fill="y")
        self.table=ttk.Treeview(box,columns=("index","title","status"),show="headings",
                   style="Flow.Treeview",selectmode="browse",yscrollcommand=scroll.set,height=3)
        for key,text,width in (("index","Step",66),("title","Stage",450),("status","Validation",150)):
            self.table.heading(key,text=text,anchor="w")
            self.table.column(key,width=width,stretch=key=="title",anchor="w")
        for tag in ("Stopped","Review","Retry","Interrupted"):
            self.table.tag_configure(tag,foreground=WARN)
        self.table.tag_configure("Passed",foreground=TEAL)
        self.table.tag_configure("Waiting",foreground=DIM)
        self.table.pack(fill="both",expand=True)
        scroll.config(command=self.table.yview)
        self.table.bind("<<TreeviewSelect>>",self.select)
        self.clear()

    def clear(self):
        self.state=None
        self.selection_cfg=None
        self.project_key=None
        self.limit.set("0.10")
        self.metric.set(False)
        self.caption.config(text="")
        self.result.config(text="Start with a saved project")
        self.amount.config(text="")
        self.bar["value"]=0
        self.table.delete(*self.table.get_children())
        self.message("Choose a project","Save the project or open an existing one. Refresh checks the sources and any saved results.")
        self.controls()

    def message(self,title,detail):
        self.selection.config(text=title[:100])
        self.detail.config(state="normal")
        self.detail.delete("1.0","end")
        self.detail.insert("1.0",detail)
        self.detail.config(state="disabled")

    def controls(self):
        ready = self.state and self.state["status"] not in ("Complete","Changed")
        for button in (self.go,self.step):
            button.config(state="normal" if ready and not self.active else "disabled")
        self.pause.config(state="normal" if self.active and self.can_pause and not self.pending.is_set() else "disabled")
        self.go.config(disabledforeground="#b4d9d6")
        self.refresh.config(state="disabled" if self.active else "normal")
        self.new.config(state="normal" if self.state and not self.active else "disabled")
        self.inspect3d.config(state="normal" if self.state and not self.active else "disabled")
        self.setup.config(state="normal" if self.app.loaded and not self.app.dirty and not self.active else "disabled")
        self.value.config(state="disabled" if self.active else "normal")
        self.confirm.config(state="disabled" if self.active else "normal")
        self.browse.config(state="normal" if self.folder() else "disabled")
        for key,b in self.app.buttons.items():
            b.config(state="disabled" if self.active and key!="Processing" else "normal")

    def review(self):
        ids=self.table.selection()
        number=int(ids[0])+1 if ids else 0
        if self.selected() and self.selected()["kind"]=="preview":
            number-=1
        self.app.show("3D preview",f"{number:02d}")

    def selected(self):
        ids = self.table.selection()
        if self.state and ids:
            return self.state["rows"][int(ids[0])]

    def folder(self):
        row=self.selected()
        if row and row.get("folder"):
            p=Path(row["folder"])
            if self.app.layout and (row["status"] in ("Stopped","Interrupted") or
                                    row["kind"] in ("forward","reverse","decode")):
                other=pilots.work(p,row["kind"],self.app.layout)
                if other.is_dir():
                    return other
            if row["kind"] in ("survey","surface","preview") and (p/"export").is_dir():
                return p/"export"
            if row["kind"]=="sparse" and (p/"sparse").is_dir():
                return p/"sparse"
            if row["kind"]=="dense" and (p/"dense"/"480").is_dir():
                return p/"dense"/"480"
            return p

    def open_folder(self):
        path=self.folder()
        if not path:
            return
        try:
            if not path.is_dir() or path.resolve()!=path:
                raise ValueError("Results unavailable. Refresh the run.")
            if os.name=="nt":
                os.startfile(str(path))
            else:
                subprocess.Popen(["open" if sys.platform=="darwin" else "xdg-open",str(path)])
        except (OSError,ValueError) as e:
            self.app.error(e)

    def select(self,*_):
        row=self.selected()
        if row:
            self.message(row["status"]+"   /   "+row["title"],row["detail"])
        self.browse.config(state="normal" if self.folder() else "disabled")

    def render(self,state,msg=""):
        self.state=state
        self.table.delete(*self.table.get_children())
        rows=state["rows"]
        for i,r in enumerate(rows):
            self.table.insert("","end",iid=str(i),values=(f"{i+1:02d}",r["title"],r["status"]),tags=(r["status"],))
        done=state["done"]
        status=state["status"]
        count=sum(r["status"]=="Review" for r in rows)
        self.caption.config(text=f"Revision {self.app.loaded['revision']}    /    Run {state['number']}")
        title=status
        if status=="Complete":
            title="Guided stages complete" if any(r["kind"] in ("survey","surface","preview","sparse") for r in rows) else "Input checks complete"
        if status=="Paused" and rows[done]["kind"]=="dense":
            title="Review sparse fit before GPU stereo"
        self.result.config(text=title+("    •    "+str(count)+" for review" if count else ""),
                           fg=WARN if status in ("Stopped","Changed","Retry","Interrupted") else TEAL)
        self.amount.config(text=f"{done} of {len(rows)} stages    /    {done/len(rows):.0%}")
        self.bar.configure(maximum=len(rows),value=done)
        self.go.config(text="Resume" if status in ("Interrupted","Retry","Paused","Stopped") else "Run all")
        if status=="Changed":
            self.message("Check source changes",state["message"])
        else:
            i=min(done,len(rows)-1)
            if status=="Paused" and done:
                i=done-1
            self.table.selection_set(str(i))
            self.table.see(str(i))
            self.select()
        self.controls()
        self.app.note(("Pause requested. Finishing this stage." if self.active and self.pending.is_set()
                       else msg or state.get("message") or "Select a stage to see its checks and saved results.")[:118])

    def stop(self):
        self.pending.set()
        self.pause.config(state="disabled")
        self.app.note("Pause requested. Finishing the current stage and saving progress.")

    def configure(self):
        app=self.app
        tk,ttk=app.tk,app.ttk
        cfg=self.selection_cfg or pilots.DEFAULT
        win=tk.Toplevel(app.root,bg=WHITE)
        win.title("Reconstruction")
        win.transient(app.root)
        win.resizable(False,False)
        box=app.frame(win)
        box.pack(padx=24,pady=20)
        def label(text,heading=False):
            widget=app.label(box,text,11 if heading else 10,INK if heading else DIM,heading)
            widget.config(justify="left",wraplength=int(500*win.winfo_fpixels("1i")/96))
            widget.pack(fill="x",pady=(9 if heading else 2,3))
            return widget
        raven=tk.BooleanVar(win,value=cfg["raven"])
        photos=tk.StringVar(win,value=cfg["photos"])
        camera=tk.StringVar(win,value=cfg["camera"])
        params=tk.StringVar(win,value=cfg["params"])
        reserve=tk.StringVar(win,value=f"{cfg['reserve_gib']:g}")
        tk.Checkbutton(box,text="Track Raven scans in both directions",variable=raven,
                       font=(FONT,11,"bold"),bg=WHITE,fg=INK).pack(anchor="w")
        label("One local preview per IMU and laser bag. Camera bags stay indexed. No automatic joins.")
        label("Underwater photogrammetry",True)
        line=app.frame(box)
        line.pack(fill="x")
        for key,text in zip(pilots.MODES,("Off","Sparse · CPU","Sparse + dense · GPU")):
            tk.Radiobutton(line,text=text,value=key,variable=photos,bg=WHITE,fg=INK,
                           state="disabled" if key=="dense" and sys.platform=="darwin" else "normal",
                           font=(FONT,10)).pack(side="left",padx=(0,10))
        label("Use Camera photos / Underwater with 5–200 perspective views per folder and one lens setting. "+
              ("Dense stereo needs NVIDIA CUDA. On Mac, use Sparse and preview existing meshes." if sys.platform=="darwin"
               else "Dense uses 5–24 views, requires NVIDIA CUDA and pauses for review."))
        label("Camera model and parameters",True)
        line=app.frame(box)
        line.pack(fill="x",pady=4)
        lens=ttk.Combobox(line,textvariable=camera,values=list(pilots.CAMERAS),width=19)
        lens.pack(side="left",padx=(0,10))
        values=ttk.Entry(line,textvariable=params,width=34)
        values.pack(side="left",fill="x",expand=True)
        hint=label("")
        def changed(*_):
            enabled=photos.get()!="off"
            lens.config(state="readonly" if enabled else "disabled")
            values.config(state="normal" if enabled else "disabled")
            hint.config(text={"SIMPLE_RADIAL":"f,cx,cy,k   ·   Leave blank to estimate",
                              "PINHOLE":"fx,fy,cx,cy   ·   Required",
                              "OPENCV":"fx,fy,cx,cy,k1,k2,p1,p2   ·   Leave blank to estimate",
                              "OPENCV_FISHEYE":"fx,fy,cx,cy,k1,k2,k3,k4   ·   Required"}[camera.get()])
        photos.trace_add("write",changed)
        camera.trace_add("write",changed)
        changed()
        line=app.frame(box)
        line.pack(fill="x",pady=(14,4))
        app.label(line,"Keep free on each processing drive (GiB)",10,INK,True).pack(side="left")
        ttk.Entry(line,textvariable=reserve,width=9).pack(side="left",padx=10)
        label("Previewing the stages starts no processing. To change an existing run, preview the settings and choose New run.")
        error=label("")
        error.config(fg=WARN)
        def apply():
            try:
                requested=pilots.settings(dict(raven=raven.get(),photos=photos.get(),camera=camera.get(),
                                               params=params.get(),reserve_gib=reserve.get()))
            except ValueError as exc:
                error.config(text=str(exc))
                return
            self.selection_cfg=requested
            win.destroy()
            self.start("status")
        app.button(box,"Preview stages",apply,TEAL,WHITE).pack(side="right")
        app.button(box,"Cancel",win.destroy).pack(side="right",padx=8)
        win.grab_set()

    def load(self):
        if self.app.busy:
            return
        if not self.app.loaded or self.app.dirty:
            self.clear()
            self.go.config(text="Save project",state="normal")
            self.app.note("Save your folder choices to prepare a run.")
            return
        self.start("status")

    def restart(self):
        from tkinter.messagebox import askyesno
        if askyesno("New run","Keep the old results and start a separate run with the displayed settings? "
                    "Only the first stage will run.",parent=self.app.root):
            self.start("next",True)

    def start(self,action,fresh=False):
        if self.app.busy:
            return
        if not self.app.loaded or self.app.dirty:
            self.app.save()
            if self.app.loaded and not self.app.dirty:
                self.app.show("Processing")
            return
        info=self.app.loaded
        if self.project_key!=info["sha256"]:
            self.selection_cfg=None
            self.project_key=info["sha256"]
        cfg=self.selection_cfg
        metric,limit=self.metric.get(),self.limit.get()
        self.pending.clear()
        self.active=True
        self.can_pause=action=="run"
        self.controls()
        self.bar.configure(mode="indeterminate")
        self.bar.start(15)
        self.result.config(text="Checking saved work…",fg=TEAL)
        def progress(state,text):
            self.app.queue.put((self.progress,(state,text),"progress"))
        def work():
            try:
                return processing.run(info,self.app.layout,action=action,metric=metric,limit=limit,
                           fresh=fresh,notify=progress,pause=self.pending.is_set,reconstruction=cfg)
            except Exception as error:
                return str(error) or type(error).__name__
        def finished(state):
            self.active=False
            self.bar.stop()
            self.bar.configure(mode="determinate")
            if isinstance(state,str):
                self.clear()
                self.project_key=info["sha256"]
                self.selection_cfg=cfg
                self.controls()
                self.message("Cannot continue",state)
                self.result.config(text="Check project and refresh",fg=WARN)
                self.app.note("Refresh after resolving the problem.")
                return
            self.selection_cfg=state["pilots"]
            if state["options"]:
                self.metric.set(bool(state["options"]["metric"]))
                self.limit.set(f"{state['options']['limit']:g}")
            self.render(state)
        self.app.launch("Checking project files and previous results…",work,finished)

    def progress(self,event):
        self.bar.stop()
        self.bar.configure(mode="determinate")
        self.render(*event)

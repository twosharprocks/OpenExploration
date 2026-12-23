"""Project preparation and checkpointed processing on the desktop."""
import os
from pathlib import Path
from queue import Queue, Empty
from threading import Thread
import sys

from . import __version__, doctor, inspection, planning, project
from .storage import Storage

INK = "#122e3a"
TEAL = "#006c65"
DIM = "#496675"
WHITE = "#ffffff"
PAPER = "#f0f5f6"
LINE = "#d7e3e5"
WARN = "#9d431e"
FONT = "Segoe UI" if sys.platform=="win32" else "Helvetica"


def setup(rows, parent, name, threshold, layout):
    name = name.strip()
    if not name or name in (".","..") or Path(name).name!=name or not parent.strip():
        raise ValueError("Choose a parent folder and enter a single project name")
    if layout:
        layout = layout.checked()
    sources=[project.source(kind,folder,medium,layout) for kind,folder,medium in rows]
    return project.make(Path(parent)/name,sources,threshold,layout)


def main(layout=None):
    try:
        import tkinter as tk
        from tkinter import messagebox
    except ImportError:
        sys.exit("The launcher requires Python with Tcl/Tk. Use python -m caveflow doctor for terminal checks.")
    try:
        window = tk.Tk()
    except tk.TclError as error:
        sys.exit(f"Cannot open a desktop window. Use the terminal commands instead. {error}")
    try:
        if layout is None and os.environ.get("CAVEFLOW_CONFIG"):
            layout=Storage.load(os.environ["CAVEFLOW_CONFIG"])
        Launcher(window,layout)
    except Exception as e:
        messagebox.showerror("CaveFlow setup",str(e),parent=window)
        window.destroy()
        return 2
    window.mainloop()
    return 0


class Launcher:
    def __init__(self,root,layout=None):
        import tkinter as tk
        from tkinter import ttk
        self.tk,self.ttk,self.root,self.layout=tk,ttk,root,layout
        self.queue=Queue()
        self.busy=False
        self.rows=[]
        self.loaded=self.report=self.system=None
        self.dirty=False
        self.default_parent=str(layout.working if layout else Path.home()/"CaveFlow projects")
        root.title("CaveFlow  /  OpenExploration")
        root.configure(bg=PAPER)
        scale=max(1,root.winfo_fpixels("1i")/96)
        width=min(int(1070*scale),root.winfo_screenwidth()-30)
        height=min(int(735*scale),root.winfo_screenheight()-90)
        root.geometry(f"{width}x{height}")
        root.minsize(min(880,width), min(590,height))
        root.option_add("*TCombobox*Listbox.font",(FONT,10))
        style=ttk.Style(root)
        style.theme_use("clam")
        style.configure("TEntry",fieldbackground=WHITE,foreground=INK,padding=7,bordercolor=LINE)
        style.configure("TCombobox",fieldbackground=WHITE,foreground=INK,padding=6,
                        background=WHITE,bordercolor=LINE,arrowcolor=TEAL)
        style.map("TCombobox",fieldbackground=[("readonly",WHITE)],selectbackground=[("readonly",WHITE)],
                  selectforeground=[("readonly",INK)])
        header=self.frame(root,INK)
        header.pack(fill="x")
        icon=tk.Canvas(header,width=46,height=45,highlightthickness=0,bg=INK)
        icon.pack(side="left",padx=(22,8),pady=12)
        for n,color in enumerate(("#5ed9b4","#97e0cc","#c2f4df")):
            icon.create_line(2+6*n,36,7+5*n,12+6*n,20,5+7*n,35-4*n,11+6*n,
                             42-6*n,34,fill=color,width=2,smooth=True)
        self.label(header,"CaveFlow",19,WHITE,True).pack(side="left")
        self.label(header,f"   /   OpenExploration   {__version__}",10,"#acccd4").pack(side="left")
        self.health=self.button(header,"Checking software…",lambda:self.show("Software"),"#204554",WHITE)
        self.health.pack(side="right",padx=24)
        tabs=self.frame(root,WHITE)
        tabs.pack(fill="x")
        self.views={}
        self.buttons={}
        self.status=self.label(root,"",10,DIM)
        self.status.pack(side="bottom",anchor="w",padx=24,pady=9)
        for name in ("Project","Software","Inspection","Plan","Processing","3D preview","Match points"):
            b=self.button(tabs,name,lambda key=name:self.show(key))
            b.config(padx=10)
            b.pack(side="left",padx=(12 if name=="Project" else 0,0),pady=5)
            self.buttons[name]=b
            self.views[name]=self.frame(root,PAPER)
        self.project_page()
        from .guided import Guided
        self.guided=Guided(self)
        from .preview_ui import Preview
        self.preview=Preview(self)
        from .match_ui import Matching
        self.matching=Matching(self)
        self.reports={}
        for key,title in (("Software","Installation checks"),("Inspection","Folder inspection"),("Plan","Processing plan")):
            view=self.views[key]
            head=self.frame(view,PAPER)
            head.pack(fill="x",pady=(0,12))
            self.label(head,title,16,INK,True).pack(side="left")
            if key=="Software":
                self.button(head,"Check again",self.refresh,TEAL,WHITE).pack(side="right")
            else:
                self.button(head,"Save report",lambda k=key:self.export(k),TEAL,WHITE).pack(side="right")
                if key=="Plan":
                    self.button(head,"Processing",lambda:self.show("Processing")).pack(side="right",padx=(8,0))
            self.button(head,"Back to project",lambda:self.show("Project")).pack(side="right",padx=10)
            box=self.frame(view)
            box.pack(fill="both",expand=True)
            scroll=ttk.Scrollbar(box)
            scroll.pack(side="right",fill="y")
            text=tk.Text(box,relief="flat",bg=WHITE,fg=INK,font=(FONT,11),padx=18,pady=15,
                         spacing3=5,wrap="word",yscrollcommand=scroll.set,width=10,height=5)
            text.pack(fill="both",expand=True)
            scroll.configure(command=text.yview)
            text.tag_configure("title",foreground=TEAL,font=(FONT,12,"bold"),spacing1=8)
            text.tag_configure("warn",foreground=WARN)
            self.reports[key]=text
            self.write(key,"Checking your installation…" if key=="Software" else
                       "Add folders on the Project tab, then choose Inspect folders or Build plan.")
        self.show("Project")
        root.protocol("WM_DELETE_WINDOW",self.close)
        root.after(60,self.poll)
        self.refresh()

    def frame(self,parent,bg=WHITE):
        return self.tk.Frame(parent,bg=bg)

    def label(self,parent,text,size=10,color=DIM,bold=False):
        return self.tk.Label(parent,text=text,bg=parent["bg"],fg=color,anchor="w",
                             font=(FONT,size,"bold" if bold else "normal"))

    def button(self,parent,text,fn,bg=WHITE,fg=TEAL):
        return self.tk.Button(parent,text=text,command=fn,relief="flat",bd=0,bg=bg,fg=fg,
               activebackground="#d5eeea",activeforeground=INK,font=(FONT,10,"bold"),
               padx=13,pady=7,highlightthickness=0,cursor="hand2")

    def project_page(self):
        tk=self.tk
        view=self.views["Project"]
        top=self.frame(view,PAPER)
        top.pack(fill="x")
        self.label(top,"Prepare a project",16,INK,True).pack(side="left")
        self.button(top,"Open project",self.open_project).pack(side="right")
        self.button(top,"New",self.new).pack(side="right",padx=8)
        self.demo_button=self.button(top,"Explore demo cave",self.open_demo,TEAL,WHITE)
        self.demo_button.pack(side="right",padx=5)
        card=self.frame(view)
        card.pack(fill="x",pady=12)
        self.name=tk.StringVar()
        self.parent=tk.StringVar(value=self.default_parent)
        self.threshold=tk.StringVar(value=f"{project.DEFAULT_MIN_IMPROVEMENT_PCT:g}")
        self.sample=tk.BooleanVar(value=False)
        self.hashes=tk.BooleanVar(value=False)
        self.fields=[]
        for n,(title,var,weight,width) in enumerate((("Project name",self.name,2,17),
                ("Save project in",self.parent,5,24),("Stop below (%)",self.threshold,0,10))):
            c=3 if n==2 else n
            card.columnconfigure(c,weight=weight)
            self.label(card,title,10,INK,True).grid(row=0,column=c,padx=10,pady=(10,3),sticky="w")
            entry=self.ttk.Entry(card,textvariable=var,font=(FONT,10),width=width)
            entry.grid(row=1,column=c,padx=10,pady=(0,12),sticky="ew")
            self.fields.append(entry)
            var.trace_add("write",self.changed)
        self.pick_parent=self.button(card,"Browse…",self.browse_parent,PAPER)
        self.pick_parent.grid(row=1,column=2,pady=(0,12))
        bottom=self.frame(view,PAPER)
        bottom.pack(side="bottom",fill="x",pady=(12,0))
        self.button(bottom,"Save project",self.save).pack(side="left")
        self.button(bottom,"Build plan",lambda:self.analyse(True),TEAL,WHITE).pack(side="right")
        self.button(bottom,"Inspect folders",lambda:self.analyse(False)).pack(side="right",padx=10)
        opts=self.frame(view,PAPER)
        opts.pack(side="bottom",fill="x",pady=(10,0))
        for title,var in (("Sample metadata (up to 5 per folder)",self.sample),
                          ("Compare same-size photos by SHA-256",self.hashes)):
            tk.Checkbutton(opts,text=title,variable=var,font=(FONT,10),fg=DIM,bg=PAPER,
                           activebackground=PAPER,command=self.invalidate).pack(side="left",padx=(0,16))
        area=self.frame(view)
        area.pack(fill="both",expand=True)
        row=self.frame(area)
        row.pack(fill="x",padx=12,pady=(10,4))
        self.label(row,"Source folders",13,INK,True).pack(side="left")
        self.button(row,"+ Add folder",self.browse_add,TEAL,WHITE).pack(side="right")
        self.label(area,"Originals stay in place. Use separate folders for dry and underwater footage.").pack(fill="x",padx=12,pady=(0,10))
        scroller=self.ttk.Scrollbar(area)
        scroller.pack(side="right",fill="y")
        canvas=tk.Canvas(area,bg=WHITE,height=60,highlightthickness=0,yscrollcommand=scroller.set)
        self.listing=self.frame(canvas)
        win=canvas.create_window(0,0,window=self.listing,anchor="nw")
        canvas.bind("<Configure>",lambda e:canvas.itemconfigure(win,width=e.width))
        self.listing.bind("<Configure>",lambda e:canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.pack(fill="both",expand=True)
        scroller.configure(command=canvas.yview)
        self.canvas=canvas
        self.listing.columnconfigure(0,weight=1)
        for n,title in enumerate(("Folder","Data type","Setting")):
            self.label(self.listing,title,10,TEAL,True).grid(row=0,column=n,padx=10,sticky="w")
        self.empty=self.label(self.listing,"No folders yet. Use + Add folder to select the first recording or survey directory.",11)
        self.empty.grid(row=1,column=0,columnspan=5,padx=12,pady=20,sticky="w")

    def add_row(self,folder,kind="auto",medium="unknown"):
        self.empty.grid_remove()
        index=len(self.rows)+1
        path=self.tk.StringVar(value=folder)
        entry=self.ttk.Entry(self.listing,textvariable=path,font=(FONT,10),width=12)
        fields=[entry]
        for values,value,width in ((project.KINDS,kind,19),(project.MEDIA,medium,14)):
            cb=self.ttk.Combobox(self.listing,state="readonly",values=list(values.values()),width=width,font=(FONT,10))
            cb.current(list(values).index(value))
            cb.bind("<<ComboboxSelected>>",self.changed)
            fields.append(cb)
        fields.append(self.button(self.listing,"Browse…",lambda:self.browse(path)))
        fields.append(self.button(self.listing,"Remove",lambda:self.remove(fields),WHITE,WARN))
        for col,w in enumerate(fields):
            w.grid(row=index,column=col,sticky="ew",padx=6,pady=6)
        self.rows.append(fields)
        path.trace_add("write",self.changed)
        entry.path_var=path
        entry.xview_moveto(1)
        self.changed()
        self.root.after_idle(lambda:self.canvas.yview_moveto(1))

    def remove(self,fields):
        self.rows.remove(fields)
        for w in fields:
            w.destroy()
        for i,row in enumerate(self.rows,1):
            for w in row:
                w.grid_configure(row=i)
        if not self.rows:
            self.empty.grid()
        self.changed()

    def browse(self,var):
        from tkinter.filedialog import askdirectory
        path=askdirectory(parent=self.root,title="Choose an existing directory",mustexist=True)
        if path:
            var.set(path)

    def browse_parent(self):
        self.browse(self.parent)

    def browse_add(self):
        from tkinter.filedialog import askdirectory
        path=askdirectory(parent=self.root,title="Choose a read-only source folder",mustexist=True)
        if path:
            self.add_row(path)

    def note(self,msg):
        self.status.config(text=msg)

    def invalidate(self):
        self.report=None
        for tab in ("Inspection","Plan"):
            if hasattr(self,"reports"):
                self.write(tab,"Run the check again after changing the inputs.")

    def changed(self,*args):
        self.dirty=True
        self.invalidate()
        self.note("Unsaved project changes")

    def open_demo(self):
        if self.busy or self.guided.active:
            self.note("Wait for the current operation before opening the example.")
            return
        from .tour_ui import Tour
        self.tour=Tour(self)

    def show(self,key,preferred=None):
        if self.guided.active:
            return
        if key in ("Processing","3D preview","Match points") and self.busy:
            self.note("Wait for the current check, then choose "+key+".")
            return
        for name,view in self.views.items():
            view.pack_forget()
            self.buttons[name].configure(bg=TEAL if name==key else WHITE,fg=WHITE if name==key else TEAL)
        self.views[key].pack(fill="both",expand=True,padx=24,pady=(16,0))
        if key=="Processing":
            self.guided.load()
        if key=="3D preview":
            self.preview.show(preferred)
        if key=="Match points":
            self.matching.show(preferred)

    def write(self,key,msg):
        box=self.reports[key]
        box.configure(state="normal")
        box.delete("1.0","end")
        for line in msg.splitlines():
            tag = "warn" if line.startswith(("ERROR","WARNING","Required","Review before")) else (
                "title" if line in ("Processing plan","Plan ready for review","Recommended sequence",
                "Folder inspection","Storage","Software for these stages") or line.startswith("CaveFlow") else "")
            box.insert("end",line+"\n",tag)
        box.configure(state="disabled")

    def launch(self,message,fn,callback):
        if self.busy:
            self.note("Please wait for the current check to finish.")
            return
        self.note(message)
        self.busy=True
        def job():
            try:
                self.queue.put((callback,fn(),None))
            except Exception as exc:
                self.queue.put((None,None,str(exc)))
        Thread(target=job,daemon=True).start()

    def poll(self):
        try:
            callback,value,error=self.queue.get_nowait()
        except Empty:
            pass
        else:
            if error=="progress":
                callback(value)
            else:
                self.busy=False
                if error is not None:
                    self.error(error)
                else:
                    callback(value)
        self.root.after(60,self.poll)

    def error(self,message):
        from tkinter.messagebox import showerror
        self.note("Check the project settings.")
        showerror("CaveFlow",str(message),parent=self.root)

    def refresh(self):
        def done(result):
            self.system=result
            self.write("Software",doctor.describe(result))
            self.health.config(text="Core ready   /   Details" if result["ready"] else "Setup needed   /   Details")
            self.note("Software checked. Build a plan to see which tools your sources need." if result["ready"]
                      else "Review the Software tab for missing requirements or storage problems.")
        folder=self.parent.get()
        self.launch("Checking software and storage…",lambda:doctor.diagnose(folder,self.layout),done)

    def snapshot(self):
        return ([(list(project.KINDS)[r[1].current()],r[0].get(),list(project.MEDIA)[r[2].current()])
                 for r in self.rows], self.parent.get(), self.name.get(), self.threshold.get())

    def analyse(self,make_plan):
        current=self.snapshot()
        samples=5 if self.sample.get() else 0
        hashes=self.hashes.get()
        prev=self.loaded if not self.dirty else None
        def run():
            info=setup(*current,self.layout)
            if prev:
                info["sha256"]=prev["sha256"]
            if not info["sources"]:
                raise ValueError("Add a folder before inspecting the project.")
            report=inspection.inspect(info,samples,hashes)
            if make_plan:
                report=planning.plan(info,report,doctor.diagnose(info["project"],self.layout))
            return report
        def ready(report):
            if current!=self.snapshot() or bool(samples)!=self.sample.get() or hashes!=self.hashes.get():
                self.note("Inputs changed while inspecting. Run the check again.")
                return
            self.report=report
            if make_plan:
                self.system=report["software"]
                self.write("Software",doctor.describe(self.system))
                self.health.config(text="Core ready   /   Details" if self.system["ready"] else "Setup needed   /   Details")
            self.write("Inspection",planning.describe(dict(report,task="inspect")))
            self.write("Plan",planning.describe(report) if make_plan else "Choose Build plan on the Project tab.")
            self.show("Plan" if make_plan else "Inspection")
            self.note("Review only. No reconstruction started. Save the project to retain a report.")
        self.launch("Reading selected folders…" if not make_plan else "Checking inputs and preparing a plan…",run,ready)

    def set_project(self,data=None):
        self.loaded=data
        while self.rows:
            self.remove(self.rows[-1])
        for field in self.fields[:2]+[self.pick_parent]:
            field.configure(state="normal")
        self.name.set(Path(data["project"]).name if data else "")
        self.parent.set(str(Path(data["project"]).parent) if data else self.default_parent)
        self.threshold.set(str(data['min_improvement_pct']) if data else f"{project.DEFAULT_MIN_IMPROVEMENT_PCT:g}")
        if data:
            for r in data["sources"]:
                self.add_row(r["folder"],r["kind"],r["medium"])
            for field in self.fields[:2]+[self.pick_parent]:
                field.configure(state="disabled")
        self.dirty=False
        self.note(f"Project revision {data['revision']}   /   {data['project']}" if data else "New project")
        self.show("Project")

    def save(self):
        if self.busy:
            self.note("Wait for the current check before saving.")
            return
        try:
            data=setup(*self.snapshot(),self.layout)
            saved=project.save(data,self.loaded,self.layout)
            report=self.report
            self.set_project(saved)
            if report:
                self.report=dict(report,project_sha256=saved["sha256"])
                self.write("Inspection",planning.describe(dict(self.report,task="inspect")))
                if report["task"]=="plan":
                    self.write("Plan",planning.describe(self.report))
        except (OSError,ValueError,RuntimeError,KeyError,TypeError) as e:
            self.error(e)

    def export(self,key):
        if not self.report or (key=="Plan" and self.report["task"]!="plan"):
            self.error("Run this check first.")
            return
        if self.dirty or not self.loaded:
            self.save()
            if self.dirty or not self.loaded:
                return
        try:
            report=self.report
            if key=="Inspection":
                report={k:v for k,v in report.items() if k not in
                        ("steps","blockers","pilot_bytes","required","software","min_improvement_pct")}
                report["task"]="inspect"
            file=project.save_report(self.loaded,report,self.layout)
            self.note(f"Saved {file.name} beside project.json")
            self.show(key)
        except (OSError,ValueError,RuntimeError,KeyError,TypeError) as e:
            self.error(e)

    def discard(self):
        from tkinter.messagebox import askyesno
        return not self.dirty or askyesno("CaveFlow","Discard unsaved project edits?",parent=self.root)

    def close(self):
        if self.guided.active:
            self.guided.stop()
            self.note("Pause requested. Close again once the checkpoint is saved.")
            return
        if self.discard() and self.matching.can_leave():
            self.root.destroy()

    def new(self):
        if self.discard():
            self.set_project()

    def open_project(self):
        from tkinter.filedialog import askdirectory
        if not self.discard():
            return
        folder=askdirectory(parent=self.root,title="Select the folder containing project.json",mustexist=True)
        if folder:
            self.launch("Opening project…",lambda:project.load(folder,self.layout),self.set_project)


if __name__=="__main__":
    sys.exit(main())

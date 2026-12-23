"""Offline review tab. All Tk calls stay on the main thread."""
from pathlib import Path
from queue import SimpleQueue, Empty
from threading import Thread
import math
import sys

from .launcher import DIM, FONT, INK, PAPER, TEAL, WHITE

EXAMPLE=("Example   /   synthetic cutaway","example",None,None)
DARK="#0c1e2a"


class Preview:
    def __init__(self,app):
        self.app=app
        tk,ttk=app.tk,app.ttk
        view=app.views["3D preview"]
        self.page=view
        self.scene=None
        self.view=None
        self.items=[]
        self.xy=None
        self.drag=None
        self.results=SimpleQueue()
        self.drawing=False
        self.pending=None
        self.generation=0
        self.job=None
        self.saved=None
        head=app.frame(view,PAPER)
        head.pack(fill="x",pady=(0,10))
        app.label(head,"3D preview",16,INK,True).pack(side="left")
        app.button(head,"Share & map",self.present).pack(side="right")
        app.button(head,"Match points",lambda:app.show("Match points",self.items[self.list.current()]
                   if self.items and self.list.current()>=0 else None),TEAL,WHITE).pack(side="right",padx=(0,6))
        self.open=app.button(head,"Open PLY or GLB",self.browse)
        self.open.pack(side="right",padx=8)
        self.list=ttk.Combobox(head,state="readonly",width=24,font=(FONT,10))
        self.list.pack(side="left",fill="x",expand=True,padx=(18,4))
        self.list.bind("<<ComboboxSelected>>",lambda e:self.load())
        panel=app.frame(view)
        panel.pack(fill="both",expand=True)
        side=app.frame(panel)
        side.pack(side="right",fill="y",padx=14,pady=10)
        def label(text="",colour=DIM,bold=False):
            box=app.label(side,text,10,colour,bold)
            box.config(justify="left",wraplength=int(208*app.root.winfo_fpixels("1i")/96))
            box.pack(fill="x",pady=2)
            return box
        label("GEOMETRY",TEAL,True)
        self.count=label("",INK,True)
        self.frame=label()
        ttk.Separator(side).pack(fill="x",pady=7)
        label("DISPLAY",TEAL,True)
        self.options={}
        for name,title in (("points","Points only"),("cameras","Camera positions"),
                           ("gaps","Coverage gaps"),("alignment","Alignment errors")):
            var=tk.BooleanVar(value=name=="cameras")
            ctrl=tk.Checkbutton(side,text=title,bg=WHITE,fg=INK,font=(FONT,10),variable=var,
                    activebackground=WHITE,anchor="w",command=self.adjust)
            ctrl.pack(fill="x")
            self.options[name]=(ctrl,var)
        self.cut=label("Cut away near side")
        self.slider=ttk.Scale(side,from_=0,to=95,command=self.adjust,length=192)
        self.slider.pack(fill="x",pady=(0,4))
        ttk.Separator(side).pack(fill="x",pady=6)
        self.measure=label("",TEAL,True)
        self.stats=label("",INK)
        self.detail=label()
        self.worst=app.button(side,"Locate largest error",self.locate,PAPER)
        self.worst.pack(fill="x",pady=6)
        left=app.frame(panel,DARK)
        left.pack(fill="both",expand=True)
        tools=app.frame(left,DARK)
        tools.pack(fill="x",padx=6,pady=6)
        for title,command in (("Orbit",lambda:self.preset(-16,19)),("Top",lambda:self.preset(0,90)),
                              ("Side",lambda:self.preset(0,0)),("−",lambda:self.zoom(.8)),
                              ("+",lambda:self.zoom(1.25)),("Fit",self.fit)):
            b=app.button(tools,title,command,"#203e4d","#dbf1f4")
            b.config(padx=10,pady=5)
            b.pack(side="left",padx=2)
        self.caption=app.label(left,"",9,"#aed1da")
        self.caption.pack(side="bottom",fill="x",padx=10,pady=7)
        self.canvas=c=tk.Canvas(left,bg=DARK,highlightthickness=0,width=100,height=100)
        c.pack(fill="both",expand=True)
        c.bind("<Configure>",lambda e:self.queue())
        c.bind("<ButtonPress-1>",self.press)
        c.bind("<B1-Motion>",self.motion)
        c.bind("<ButtonRelease-1>",self.release)
        c.bind("<MouseWheel>",lambda e:self.zoom(1.13 if e.delta>0 else 1/1.13))
        if sys.platform.startswith("linux"):
            c.bind("<Button-4>",lambda e:self.zoom(1.13))
            c.bind("<Button-5>",lambda e:self.zoom(1/1.13))
        self.list.config(values=[EXAMPLE[0]])
        self.list.current(0)

    def show(self,preferred=None):
        if self.app.busy:
            return
        app=self.app
        self.scene=None
        self.generation+=1
        self.canvas.delete("all")
        self.list.config(state="disabled")
        self.open.config(state="disabled")
        self.caption.config(text="Checking saved results…")
        info=app.loaded if not app.dirty else None
        def work():
            try:
                from . import preview
                return preview.catalog(info,app.layout),None
            except Exception as exc:
                return [],str(exc)
        def done(result):
            items,warning=result
            self.items=items+[EXAMPLE]
            self.list.config(values=[it[0] for it in self.items],state="readonly")
            target=next((i for i,it in enumerate(items) if it[0].startswith(str(preferred)+" ")),None)
            self.list.current(target if target is not None else max(0,len(items)-1))
            self.load(warning=warning)
        app.launch("Verifying saved results…",work,done)

    def present(self):
        if self.scene is None:
            return self.app.error("Load a model in the preview first.")
        try:
            from .designer_ui import Designer
            Designer(self.app,self.app.root,self.scene)
        except (ValueError,ImportError) as exc:
            self.app.error(str(exc))

    def browse(self):
        from tkinter.filedialog import askopenfilename
        if self.app.busy:
            return
        path=askopenfilename(parent=self.app.root,title="Open a trusted PLY or CaveFlow GLB",
                             filetypes=[("Geometry",("*.ply","*.glb")),("All files","*")])
        if path:
            p=Path(path)
            self.items.append(("Local file   /   "+p.name,"file",p,None))
            self.list.config(values=[it[0] for it in self.items])
            self.list.current(len(self.items)-1)
            self.load()

    def load(self,warning=None):
        try:
            from . import preview,viewport
        except ImportError as e:
            self.open.config(state="normal")
            self.caption.config(text="Check NumPy and Pillow on the Software tab.")
            self.app.note(str(e))
            return
        if self.app.busy or not self.items:
            return
        item=self.items[self.list.current()]
        self.list.config(state="disabled")
        self.open.config(state="disabled")
        self.generation+=1
        self.scene=None
        self.canvas.delete("all")
        self.caption.config(text="Reading geometry…")
        self.xy=None
        for field in (self.frame,self.count,self.stats,self.measure,self.detail):
            field.config(text="")
        def work():
            try:
                return preview.load(item)
            except Exception as exc:
                return str(exc) or type(exc).__name__
        def done(scene):
            self.list.config(state="readonly")
            self.open.config(state="normal")
            if isinstance(scene,str):
                self.caption.config(text="Could not open this view")
                self.detail.config(text=scene[:120])
                self.app.note(scene[:118])
                return
            self.scene=scene
            self.view=viewport.View()
            s=scene
            info=f"{len(s.xyz):,} vertices"
            if s.faces is not None:
                info+=f" · {len(s.faces):,} faces"
            if s.lines is not None:
                info+=f" · {len(s.lines):,} legs"
            self.count.config(text=info)
            self.frame.config(text=s.note)
            for key,available in (("points",s.faces is not None and len(s.faces)<=500000),
                                  ("gaps",s.lines is None),("alignment",s.errors is not None),
                                  ("cameras",s.cameras is not None)):
                ctrl,var=self.options[key]
                ctrl.config(state="normal" if available else "disabled")
                var.set(key=="cameras" and available)
            self.options["cameras"][0].config(text="Scanner path" if s.look is None and s.cameras is not None else "Camera positions")
            self.worst.config(state="normal" if s.errors is not None else "disabled")
            self.measure.config(text=s.measure or "No fit measurements")
            if s.errors is not None:
                import numpy as np
                self.stats.config(text=f"Median {np.median(s.errors):.4g} {s.error_unit}  ·  Max {s.errors.max():.4g} {s.error_unit}")
            self.slider.set(0)
            self.adjust()
            app=self.app
            app.note(warning or ("Synthetic example. Open a project with verified results or select a local file."
                                  if item==EXAMPLE else "Read-only preview. Return to Processing to review or resume the run."))
        self.app.launch("Loading 3D review…",work,done)

    def adjust(self,*_):
        if self.scene is None:
            return
        from dataclasses import replace
        self.view=replace(self.view,trim=int(self.slider.get()),**{k:v.get() for k,(_,v) in self.options.items()})
        self.cut.config(text=f"Cut away near side   {self.view.trim}%")
        s=self.scene
        text=[]
        if self.view.alignment:
            import numpy as np
            text.append(f"Teal to red · 0 to {np.percentile(s.errors,95):.3g} {s.error_unit} (95th percentile). White ring marks maximum.")
        if self.view.gaps:
            text.append("Amber marks open edges or projected gaps. Check other angles.")
        if not text:
            if s.cameras is not None:
                text.append(f"{len(s.names):,} poses. Click a teal marker to inspect it.")
            else:
                text.append("Inspect from another angle before interpreting gaps.")
        self.detail.config(text=" ".join(text))
        self.queue()

    def change(self,**kw):
        if self.scene is None:
            return
        from dataclasses import replace
        self.view=replace(self.view,**kw)
        self.queue()

    def preset(self,yaw,pitch):
        self.change(yaw=yaw,pitch=pitch,pan=(0,0),zoom=1)

    def fit(self):
        self.slider.set(0)
        self.change(zoom=1,pan=(0,0),selected=-1)

    def locate(self):
        if self.scene is None or self.scene.errors is None:
            return
        from .viewport import transform
        self.options["alignment"][1].set(True)
        self.slider.set(0)
        self.adjust()
        s=self.scene
        i=int(s.errors.argmax())
        self.change(pan=(0,0),zoom=max(1.6,self.view.zoom))
        size=self.size()
        q=transform(s,self.view,size)[0](s.checks[i:i+1])[0]
        self.change(pan=(size[0]/2-q[0],size[1]/2-q[1]))
        text=str(s.check_names[i])
        if s.error_unit=="px" and s.checks is not s.cameras:
            text="Sparse landmark "+text
        self.detail.config(text=f"{text}   ·   {s.errors[i]:.4g} {s.error_unit}\nWhite ring marks this location.")

    def zoom(self,factor):
        if self.scene is not None:
            z=max(.1,min(50,self.view.zoom*factor))
            self.change(zoom=z,pan=tuple(k*z/self.view.zoom for k in self.view.pan))

    def press(self,e):
        if self.scene is not None:
            self.drag=(e.x,e.y,self.view,e.state&1)

    def motion(self,e):
        if self.scene is None or not self.drag:
            return
        x,y,v,pan=self.drag
        if pan:
            self.change(pan=(v.pan[0]+e.x-x,v.pan[1]+e.y-y))
        else:
            self.change(yaw=v.yaw+(e.x-x)*.45,pitch=max(-90,min(90,v.pitch+(e.y-y)*.45)))

    def release(self,e):
        if self.scene is None or not self.drag:
            return
        x,y,_,_=self.drag
        self.drag=None
        if abs(x-e.x)+abs(y-e.y)<5 and self.xy is not None:
            import numpy as np
            d=np.linalg.norm(self.xy-[e.x,e.y],axis=1)
            i=int(d.argmin())
            if d[i]<15:
                self.change(selected=i)
                p=self.scene.cameras[i]
                self.detail.config(text=f"{self.scene.names[i]}\nXYZ   "+", ".join(f"{n:.3g}" for n in p)+" "+self.scene.units)
        self.queue()

    def size(self):
        return min(2400,max(10,self.canvas.winfo_width())),min(1800,max(10,self.canvas.winfo_height()))

    def queue(self):
        if self.scene is None:
            return
        self.generation+=1
        self.pending=(self.generation,self.scene,self.view,self.size(),bool(self.drag))
        if not self.drawing:
            if self.job:
                self.canvas.after_cancel(self.job)
            self.job=self.canvas.after(12,self.draw)

    def draw(self):
        from .viewport import render
        self.job=None
        if not self.pending or self.scene is None:
            return
        args=self.pending
        self.pending=None
        self.drawing=True
        def work():
            try:
                self.results.put((args[0],render(*args[1:])))
            except Exception as exc:
                self.results.put((args[0],str(exc)))
        Thread(target=work,daemon=True).start()
        self.canvas.after(18,self.poll)

    def poll(self):
        try:
            gen,out=self.results.get_nowait()
        except Empty:
            self.canvas.after(18,self.poll)
            return
        self.drawing=False
        if gen==self.generation and self.scene is not None:
            if isinstance(out,str):
                self.caption.config(text=out[:100])
            else:
                self.paint(*out)
        if self.pending:
            self.draw()

    def paint(self,img,xy,scale):
        from PIL import ImageTk
        self.xy=xy
        c=self.canvas
        self.saved=ImageTk.PhotoImage(img,master=c)
        c.delete("all")
        c.create_image(0,0,image=self.saved,anchor="nw")
        w,h=img.size
        from .viewport import basis
        for name,axis,colour in zip("XYZ",basis(self.view).T,("#ff8c7b","#6bdec5","#8abffa")):
            x,y=axis[:2]
            if abs(x)+abs(y)>.08:
                c.create_line(44,h-42,44+23*x,h-42+23*y,fill=colour,width=2)
                c.create_text(44+33*x,h-42+33*y,text=name,fill=colour,font=(FONT,9,"bold"))
        raw=100/scale
        base=10**math.floor(math.log10(raw))
        distance=max(k*base for k in (1,2,5,10) if k*base<=raw*1.000001)
        x=w-20-distance*scale
        c.create_line(x,h-18,w-20,h-18,fill=WHITE,width=2)
        c.create_text(w-20,h-32,anchor="e",text=f"{distance:g} {self.scene.units}",fill=WHITE,font=(FONT,9))
        fallback=self.scene.faces is not None and len(self.scene.faces)>500000
        self.caption.config(text=("Large mesh · vertex view   /   " if fallback else "")+
                            "Drag to orbit    ·    Shift + drag to pan    ·    Scroll to zoom")

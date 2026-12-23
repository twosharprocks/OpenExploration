"""An isolated, synthetic first survey. The active project is never replaced."""
from dataclasses import replace
import os
from pathlib import Path
import subprocess
import sys
from tkinter import filedialog, messagebox
from uuid import uuid4

import numpy as np
from PIL import ImageTk

from . import tour, viewport
from .launcher import INK, PAPER, TEAL, WHITE, DIM, WARN

DARK="#0c1e2a"
MINT="#73e9ca"
GOLD="#ffd27b"

STEPS=(
    ("Explore","Follow the passage",
     "Drag to rotate the cave. Click a survey station to inspect its position. Switch to plan view to see the two routes through the hall."),
    ("Check","Would this loop pass?",
     "The route returns to Fork. A small difference between the measured start and end is normal. Try introducing a bad shot, then restore it."),
    ("Export","Keep the opening",
     "Save a fresh project, then open the HTML viewer or design a map. Follow cut B across the opening. Missing data should stay visible as a gap."))


class Tour:
    def __init__(self,app):
        self.app=app
        tk=app.tk
        w=self.win=tk.Toplevel(app.root)
        w.title("Lantern Hall  /  CaveFlow")
        w.configure(bg=PAPER)
        w.geometry(f"{min(1090,w.winfo_screenwidth()-48)}x{min(700,w.winfo_screenheight()-90)}")
        w.minsize(800,530)
        if app.root.winfo_viewable():
            w.transient(app.root)
        w.protocol("WM_DELETE_WINDOW",self.close)
        self.scene=tour.surface()
        self.busy=False
        self.timer=self.drag=self.xy=None
        self.selected=0
        self.bad=tk.BooleanVar(w,False)
        self.lines=tk.BooleanVar(w,True)
        self.step=0
        self.outputs={}
        header=app.frame(w,INK)
        header.pack(fill="x")
        app.label(header,"Lantern Hall",17,WHITE,True).pack(side="left",padx=(20,12),pady=12)
        app.label(header,"SYNTHETIC CAVE    /    9 STATIONS",9,MINT,True).pack(side="left")
        app.button(header,"Close",self.close,"#204554",WHITE).pack(side="right",padx=14)
        body=app.frame(w,PAPER)
        body.pack(expand=True,fill="both",padx=14,pady=14)
        right=app.frame(body,WHITE)
        right.pack(side="right",fill="y",padx=(12,0))
        self.tabs=[]
        row=app.frame(right,WHITE)
        row.pack(fill="x",padx=10,pady=12)
        for j,(label,*_) in enumerate(STEPS):
            b=app.button(row,f"{j+1}  {label}",lambda i=j:self.switch(i))
            b.config(padx=7)
            b.pack(side="left",expand=True,fill="x")
            self.tabs.append(b)
        def note(size=10,color=DIM,bold=False):
            widget=app.label(right,"",size,color,bold)
            widget.config(wraplength=255,justify="left")
            widget.pack(fill="x",padx=15,pady=5)
            return widget
        self.heading=note(14,INK,True)
        self.help=note()
        self.metric=note(12,TEAL,True)
        self.reason=note()
        self.fault=tk.Checkbutton(right,text="Introduce a bad shot",variable=self.bad,
            bg=WHITE,fg=INK,command=self.solve,anchor="w",highlightthickness=0)
        self.footer=app.frame(right,WHITE)
        self.footer.pack(side="bottom",fill="x",padx=14,pady=10)
        self.next=app.button(self.footer,"",lambda:self.switch(self.step+1),TEAL,WHITE)
        self.save=app.button(self.footer,"Save demo project…",self.export,TEAL,WHITE)
        self.status=app.label(self.footer,"",9,DIM,True)
        self.status.config(wraplength=255,justify="left")
        self.status.pack(fill="x",pady=6)
        self.links=app.frame(self.footer,WHITE)
        for label,key,ext in (("Surface map","surface","map.pdf"),("Survey map","survey","map.pdf"),
                              ("HTML viewer","project","Lantern Hall.html"),("Design map","design",""),
                              ("3D files","surface",""),("Project","project","")):
            i=len(self.links.winfo_children())
            b=app.button(self.links,label,lambda k=key,e=ext:self.open(k,e),PAPER,TEAL)
            b.config(padx=6)
            b.grid(row=i//2,column=i%2,padx=2,pady=2,sticky="ew")
            self.links.columnconfigure(i%2,weight=1)
        left=app.frame(body,DARK)
        left.pack(side="left",fill="both",expand=True)
        bar=app.frame(left,DARK)
        bar.pack(fill="x",padx=9,pady=8)
        for key,yaw,pitch in (("Orbit",-17,38),("Plan",0,90),("Side",0,0)):
            button=app.button(bar,key,lambda a=yaw,b=pitch:self.preset(a,b),"#204554",WHITE)
            button.config(padx=9)
            button.pack(side="left",padx=2)
        tk.Checkbutton(bar,text="Survey",variable=self.lines,command=self.draw,bg=DARK,
            activebackground=DARK,activeforeground=MINT,fg=MINT,selectcolor=INK,
            highlightthickness=0).pack(side="right")
        self.readout=app.label(left,"",10,MINT,True)
        self.readout.pack(side="bottom",fill="x",padx=14,pady=10)
        self.canvas=c=tk.Canvas(left,bg=DARK,highlightthickness=0,width=100,height=100)
        c.pack(fill="both",expand=True)
        c.bind("<Configure>",self.queue)
        c.bind("<ButtonPress-1>",self.press)
        c.bind("<B1-Motion>",self.motion)
        c.bind("<ButtonRelease-1>",self.release)
        self.switch(0)
        w.grab_set()

    def switch(self,i):
        if self.busy:
            return
        self.step=i
        for j,b in enumerate(self.tabs):
            b.config(bg=TEAL if i==j else PAPER,fg=WHITE if i==j else TEAL)
        self.heading.config(text=STEPS[i][1])
        self.help.config(text=STEPS[i][2])
        for widget in (self.next,self.save,self.fault,self.links):
            widget.pack_forget()
        self.status.config(text="")
        if i==1:
            self.fault.pack(fill="x",padx=12,pady=6)
        if i<2:
            self.next.config(text=("Check the loop  →","Review exports  →")[i])
            self.next.pack(fill="x")
        else:
            if self.outputs:
                self.links.pack(fill="x",pady=6)
            self.save.pack(fill="x")
        self.lines.set(i!=2)
        self.view=viewport.View(yaw=-17 if i==0 else 0,pitch=38 if i==0 else 90,gaps=i==2)
        self.solve()

    def solve(self):
        self.stations,self.edges,self.names,self.info=tour.example(self.bad.get())
        gap=100*max(self.info["raw_cycle_misclosures_m"].values())
        failed=self.info["status"]=="REVIEW"
        self.save.config(state="disabled" if failed else "normal")
        self.metric.config(text=f"{gap:.1f} cm   /   10 cm limit",fg=WARN if failed else TEAL)
        message=(("Clear the bad shot to restore the original survey." if self.step==1 else
                  "Review required. Return to Check and restore the South to Fork shot.") if failed else
                 "Within this example’s tolerance. The largest station leg correction is "
                 f"{100*self.info['max_adjustment_m']:.1f} cm.")
        self.reason.config(text=message)
        self.draw()

    def preset(self,a,b):
        self.view=replace(self.view,yaw=a,pitch=b)
        self.draw()

    def press(self,e):
        self.drag=e.x,e.y,self.view

    def motion(self,e):
        if self.drag:
            x,y,v=self.drag
            self.view=replace(v,yaw=v.yaw+(e.x-x)*.5,pitch=max(-89,min(90,v.pitch+(e.y-y)*.5)))
            self.draw(True)

    def release(self,e):
        if self.drag and self.lines.get() and self.xy is not None:
            x,y,v=self.drag
            if abs(x-e.x)+abs(y-e.y)<5:
                d=np.linalg.norm(self.xy-[e.x,e.y],axis=1)
                if d.min()<20:
                    self.selected=int(d.argmin())
                    self.view=v
        self.drag=None
        self.draw()

    def queue(self,event):
        if self.timer:
            self.win.after_cancel(self.timer)
        self.timer=self.win.after(60,self.refresh)

    def refresh(self):
        self.timer=None
        self.draw()

    def draw(self,quick=False):
        c=self.canvas
        size=c.winfo_width(),c.winfo_height()
        if min(size)<20:
            return
        img,_,scale=viewport.render(self.scene,self.view,size,quick)
        self.photo=ImageTk.PhotoImage(img)
        c.delete("all")
        c.create_image(0,0,image=self.photo,anchor="nw")
        self.xy=viewport.transform(self.scene,self.view,size)[0](self.stations)[:,:2]
        if self.lines.get():
            for i,j in self.edges:
                color="#ff7777" if self.bad.get() and (i,j)==(6,2) else MINT
                c.create_line(*self.xy[i],*self.xy[j],fill=DARK,width=5)
                c.create_line(*self.xy[i],*self.xy[j],fill=color,width=2)
            for i,(x,y) in enumerate(self.xy):
                active=i==self.selected
                r=7 if active else 4
                c.create_oval(x-r,y-r,x+r,y+r,fill=GOLD if active else MINT,outline=DARK,width=2)
                if active:
                    text=c.create_text(x,max(14,y-22),text=self.names[i],fill=GOLD)
                    box=c.create_rectangle(*c.bbox(text),fill=DARK,outline=DARK)
                    c.tag_lower(box,text)
            x,y,z=self.stations[self.selected]
            msg=f"{self.names[self.selected]}    /    E {x:.1f}    N {y:.1f}    Z {z:.1f} m"
        else:
            msg="Blank centre   /   No sampled surface" if self.step==2 else "Survey hidden   /   Synthetic surface"
        self.readout.config(text=msg)
        c.create_line(16,size[1]-16,16+scale*5,size[1]-16,width=2,fill=WHITE)
        c.create_text(22+scale*5,size[1]-16,anchor="w",text="5 m",fill=WHITE)

    def export(self):
        if self.busy or self.info["status"]=="REVIEW":
            return
        if self.app.layout:
            messagebox.showinfo("Storage profile","Start CaveFlow without a storage profile to save this self-contained example.",parent=self.win)
            return
        parent=filedialog.askdirectory(title="Choose a local parent folder for a new practice project",
                                       parent=self.win,mustexist=True)
        if not parent:
            return
        folder=Path(parent)/("Lantern Hall "+uuid4().hex[:8])
        if self.app.loaded:
            protected=[self.app.loaded["project"]]+[r["folder"] for r in self.app.loaded["sources"]]
            if any(folder.resolve().is_relative_to(Path(p).resolve()) for p in protected):
                messagebox.showerror("Demo export","Choose a folder outside your active project and sources.",parent=self.win)
                return
        from queue import SimpleQueue
        from threading import Thread
        events=SimpleQueue()
        self.busy=True
        self.save.config(state="disabled")
        self.status.config(text="Generating survey and surface…")
        def work():
            try:
                events.put(("done",tour.build(folder,lambda msg:events.put(("progress",msg)))))
            except Exception as exc:
                events.put(("error",str(exc)))
        def poll():
            while not events.empty():
                kind,value=events.get()
                if kind=="progress":
                    self.status.config(text=value[:75])
                    continue
                self.busy=False
                self.save.config(state="normal")
                if kind=="error":
                    self.status.config(text="Export stopped")
                    messagebox.showerror("Demo export",value,parent=self.win)
                else:
                    self.outputs=dict(value,project=folder)
                    self.switch(2)
                    self.status.config(text="Saved   /   "+folder.name)
                return
            self.win.after(90,poll)
        Thread(target=work,daemon=True).start()
        poll()

    def open(self,key,ext):
        if key=="design":
            from .designer_ui import Designer
            from . import preview
            scene=(preview.read_export(self.outputs["surface"]/"model.glb") if self.outputs else self.scene)
            return Designer(self.app,self.win,scene,demo=True)
        path=self.outputs[key]/ext
        try:
            if not path.exists() or path.resolve()!=path:
                raise ValueError("Check the demo folder.")
            if os.name=="nt":
                os.startfile(str(path))
            else:
                subprocess.Popen(["open" if sys.platform=="darwin" else "xdg-open",str(path)])
        except (OSError,ValueError) as exc:
            messagebox.showerror("Demo",str(exc),parent=self.win)

    def close(self):
        if self.busy:
            return
        if self.timer:
            self.win.after_cancel(self.timer)
        self.win.destroy()

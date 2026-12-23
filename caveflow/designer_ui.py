"""A read-only plan with editable cut and label overlays."""
from copy import deepcopy
from pathlib import Path
from queue import SimpleQueue
from threading import Thread
from tkinter import filedialog, messagebox, simpledialog
from uuid import uuid4

import numpy as np
from PIL import ImageTk

from . import design, storage, viewport, web_view
from .launcher import DIM, INK, PAPER, TEAL, WHITE, FONT

DARK="#0c1e2a"
GOLD="#ffcf80"
MINT="#69eac6"
TOOLS=("Vertical cut","Horizontal cut","Label","Remove")


class Designer:
    def __init__(self,app,parent,scene,demo=False):
        self.app,self.scene=app,scene
        self.d=design.start(scene)
        if demo:
            self.d.update(title="Lantern Hall",author="CaveFlow",north="grid")
        self.history=[]
        self.cache={}
        self.drag=self.size=self.job=None
        self.busy=False
        tk,ttk=app.tk,app.ttk
        self.previous=parent.grab_current()
        w=self.win=tk.Toplevel(parent)
        w.title("Share & map  /  CaveFlow")
        w.geometry(f"{min(1120,w.winfo_screenwidth()-42)}x{min(740,w.winfo_screenheight()-84)}")
        w.minsize(800,550)
        w.configure(bg=PAPER)
        if parent.winfo_viewable():
            w.transient(parent)
        w.protocol("WM_DELETE_WINDOW",self.close)
        self.confirm=tk.BooleanVar(w,demo)
        self.fields={k:tk.StringVar(w,self.d[k]) for k in ("title","author","style","north")}
        right=app.frame(w)
        right.pack(side="right",fill="y",padx=(0,12),pady=12)
        side=app.frame(right)
        side.pack(fill="both",expand=True,padx=16,pady=10)
        app.label(side,"Share & map",16,INK,True).pack(fill="x")
        app.label(side,f"{len(scene.xyz):,} vertices  ·  {scene.units}  ·  full geometry",9).pack(fill="x")
        for key,label,choices in (("title","Public title",()),("author","Map by",()),
                                  ("style","A2 layout",design.STYLES),("north","+Y north",design.NORTH)):
            row=app.frame(side)
            row.pack(fill="x",pady=3)
            app.label(row,label,9).pack(side="left")
            field=(ttk.Combobox(row,values=choices,state="readonly",width=20) if choices
                   else ttk.Entry(row,width=22))
            field.configure(textvariable=self.fields[key])
            field.pack(side="right")
        ttk.Checkbutton(side,text="Metres, Z up and +Y north verified",variable=self.confirm).pack(anchor="w",pady=6)
        self.buttons=[]
        def button(box,label,action,bg=PAPER,fg=TEAL):
            b=app.button(box,label,action,bg,fg)
            b.config(pady=5,padx=6)
            b.pack(side="left",expand=True,fill="both",padx=1)
            self.buttons.append(b)
            return b
        def row():
            r=app.frame(side)
            r.pack(fill="x",pady=3)
            return r
        actions=row()
        button(actions,"Open design",self.load)
        button(actions,"Save design",lambda:self.save("design"))
        self.pdf=button(row(),"Export A2 maps…",lambda:self.save("pdf"),TEAL,WHITE)
        button(row(),"Save offline HTML…",lambda:self.save("html"))
        self.status=app.label(side,"",9,DIM)
        self.status.configure(wraplength=268,justify="left")
        self.status.pack(fill="x",pady=6)
        self.profile=tk.Canvas(side,bg=DARK,highlightthickness=0,width=272,height=80)
        self.profile.pack(fill="both",expand=True)
        self.profile.bind("<Configure>",lambda e:self.profiles())
        left=app.frame(w,DARK)
        left.pack(fill="both",expand=True,padx=12,pady=12)
        bar=app.frame(left,DARK)
        bar.pack(fill="x",padx=12,pady=10)
        app.label(bar,"PLAN   /   +Y ↑",10,MINT,True).pack(side="left")
        self.tool=ttk.Combobox(bar,values=TOOLS,state="readonly",width=15)
        self.tool.current(0)
        self.tool.pack(side="left",padx=12)
        app.button(bar,"Undo",self.undo,PAPER,TEAL).pack(side="right")
        self.plan=tk.Canvas(left,bg=DARK,highlightthickness=0,width=400,height=310,cursor="crosshair")
        self.plan.pack(fill="both",expand=True)
        self.plan.bind("<Configure>",self.resize)
        self.plan.bind("<ButtonPress-1>",self.down)
        self.plan.bind("<B1-Motion>",self.motion)
        self.plan.bind("<ButtonRelease-1>",self.up)
        hint=app.label(left,"Click to add a cut or label. Drag a letter or dot to move it.",9,WHITE)
        hint.configure(wraplength=410,justify="left")
        hint.pack(anchor="w",padx=12,pady=9)
        self.say("HTML shares the full shape and title. Review for sensitive details before sharing.")
        if scene.lines is not None:
            self.say("Survey linework supports HTML. Load a surface or cloud for A2 maps.")
            for b in self.buttons[:3]:
                b.config(state="disabled")
        w.grab_set()

    def say(self,text):
        self.status.config(text=text)

    def resize(self,event):
        if self.job:
            self.win.after_cancel(self.job)
        self.job=self.win.after(100,self.paint)

    def paint(self):
        self.job=None
        c=self.plan
        size=(c.winfo_width(),c.winfo_height())
        if min(size)<10:
            return
        if size!=self.size:
            view=viewport.View(0,90,cameras=False)
            im,_,self.scale=viewport.render(self.scene,view,size)
            self.photo=ImageTk.PhotoImage(im,master=self.win)
            self.origin=viewport.transform(self.scene,view,size)[0](np.zeros((1,3)))[0,:2]
            self.size=size
        c.delete("all")
        c.create_image(0,0,anchor="nw",image=self.photo)
        self.handles=[]
        def xy(x,y):
            return self.origin+np.array([x,-y])*self.scale
        for i,row in enumerate(self.d["sections"]):
            axis,at=row["axis"],row["at_m"]
            col=self.cut(row).reshape(-1,2)[:,0]
            a,b=[xy(u,at) if axis else xy(at,-u) for u in (col.min(),col.max())]
            c.create_line(*a,*b,dash=(5,3),fill=GOLD,width=2)
            x,y=a
            c.create_oval(x-11,y-11,x+11,y+11,fill=GOLD,outline=DARK)
            c.create_text(x,y,text="ABCD"[i],fill=DARK,font=(FONT,10,"bold"))
            self.handles.append((a,"sections",i))
        for i,row in enumerate(self.d["pins"]):
            x,y=p=xy(*row["en_m"])
            X,Y=x+(-21 if row["right"] else 21),y+np.sign(row["offset_mm"][1])*23
            c.create_line(x,y,X,Y,fill=MINT,width=2)
            c.create_oval(x-5,y-5,x+5,y+5,fill=MINT,outline=DARK)
            t=c.create_text(X,Y,text=row["text"],fill=WHITE,anchor="e" if row["right"] else "w",
                            font=(FONT,10,"bold"))
            c.create_rectangle(*c.bbox(t),fill=DARK,outline="")
            c.tag_raise(t)
            self.handles.append((p,"pins",i))
        self.profiles()

    def cut(self,row):
        key=row["axis"],row["at_m"]
        if key not in self.cache:
            self.cache[key]=design.section(self.scene,*key)
        return self.cache[key]

    def profiles(self):
        c=self.profile
        c.delete("all")
        width,height=c.winfo_width(),c.winfo_height()
        if width<50 or height<15:
            return
        items=self.d["sections"]
        h=height/max(1,len(items))
        for i,r in enumerate(items):
            s=self.cut(r)
            p=s.reshape(-1,2)
            centre=(p.max(0)+p.min(0))*.5
            x,y=np.ptp(p,0)
            k=max(.01,min((width-45)/x,(h-9)/y))
            y0=h*(i+.5)
            c.create_text(14,y0,text="ABCD"[i],fill=GOLD)
            for v in (s[::max(1,len(s)//1200)]-centre)*[k,-k]+[width/2+10,y0]:
                if v.ndim==2:
                    c.create_line(*v.ravel(),fill=MINT)
                else:
                    c.create_line(*v,v[0]+1,v[1],fill=MINT)
        self.cache={k:v for k,v in self.cache.items() if any(k==(r["axis"],r["at_m"]) for r in items)}

    def down(self,e):
        if not self.size or self.busy or self.scene.lines is not None:
            return
        self.drag=next(((key,i) for p,key,i in reversed(self.handles)
                        if np.linalg.norm(p-[e.x,e.y])<14),("new",0))

    def motion(self,e):
        if self.drag and self.drag[0]!="new":
            self.plan.delete("ghost")
            self.plan.create_oval(e.x-8,e.y-8,e.x+8,e.y+8,outline=WHITE,tags="ghost")

    def up(self,e):
        if not self.drag:
            return
        key,i=self.drag
        self.drag=None
        self.plan.delete("ghost")
        p=((np.array([e.x,e.y])-self.origin)*[1,-1]/self.scale).tolist()
        d=deepcopy(self.d)
        tool=self.tool.current()
        try:
            if tool==3:
                if key=="new":
                    return self.say("Select a letter or label dot to remove it.")
                d[key].pop(i)
            elif key=="pins" or (tool==2 and key=="new"):
                if key=="new":
                    if len(d["pins"])>=12:
                        return self.say("Remove a label before adding another.")
                    text=simpledialog.askstring("Plan label","Label text",parent=self.win)
                    if not text:
                        return
                    d["pins"].append(design.pin(self.scene,*p,text))
                else:
                    d[key][i]=design.pin(self.scene,*p,d[key][i]["text"])
            else:
                axis=d[key][i]["axis"] if key=="sections" else tool
                r=dict(axis=axis,at_m=p[axis])
                if key=="new" and len(d["sections"])>=4:
                    return self.say("Four cuts selected. Move a letter or remove one first.")
                self.cut(r)
                if key=="new":
                    d["sections"].append(r)
                else:
                    d[key][i]=r
            self.history=(self.history+[self.d])[-40:]
            self.d=d
            self.paint()
            self.say("Check labels and scale on the exported sheets. Section previews fit independently.")
        except ValueError as exc:
            self.say(str(exc))

    def undo(self):
        if self.history and not self.busy:
            self.d=self.history.pop()
            self.paint()

    def load(self):
        path=filedialog.askopenfilename(parent=self.win,filetypes=[("Map design","*.json")])
        if not path:
            return
        try:
            self.d=design.read(self.scene,path)
            self.history.clear()
            for k,v in self.fields.items():
                v.set(self.d[k])
            self.confirm.set(False)
            self.paint()
            self.say("Design loaded. Recheck scale and north before exporting.")
        except (OSError,ValueError,RecursionError) as exc:
            self.say(str(exc))

    def save(self,mode):
        if self.busy:
            return
        d=dict(self.d,**{k:v.get() for k,v in self.fields.items()})
        confirmed=self.confirm.get()
        if mode=="pdf" and not confirmed:
            return self.say("Verify metres, Z up and +Y north before exporting.")
        if mode=="pdf":
            folder=filedialog.askdirectory(parent=self.win,mustexist=True,title="Parent for a new map folder")
            path=Path(folder)/("Maps-"+uuid4().hex[:8]) if folder else None
        else:
            path=filedialog.asksaveasfilename(parent=self.win,title="Choose a new filename",
                defaultextension=".html" if mode=="html" else ".json")
        if not path:
            return
        try:
            path=Path(path).resolve()
            storage._local(path)
            if self.app.layout:
                path=self.app.layout.write(path)
            if self.app.loaded:
                protected=[self.app.loaded["project"]]+[r["folder"] for r in self.app.loaded["sources"]]
                if any(path.is_relative_to(Path(p).resolve()) for p in protected):
                    raise ValueError("Choose a destination outside the project and sources.")
            if path.exists():
                raise ValueError("Choose a new filename. Existing files stay unchanged.")
            if mode=="design" and path.suffix.lower()!=".json":
                raise ValueError("Save designs as .json")
        except (OSError,ValueError) as exc:
            return self.say(str(exc))
        self.busy=True
        for b in self.buttons:
            b.config(state="disabled")
        self.say("Preparing export…")
        q=SimpleQueue()
        def work():
            try:
                if mode=="html":
                    web_view.export(self.scene,path,d["title"])
                elif mode=="design":
                    design.write(path,design.validate(self.scene,d))
                else:
                    design.publish(self.scene,d,path,confirmed=confirmed)
                q.put(None)
            except Exception as exc:
                q.put(str(exc) or "Export failed")
        def poll():
            if q.empty():
                self.win.after(70,poll)
                return
            self.busy=False
            for b in self.buttons:
                b.config(state="normal")
            if self.scene.lines is not None:
                for b in self.buttons[:3]:
                    b.config(state="disabled")
            error=q.get()
            self.say(error or "Saved "+path.name)
            if not error:
                messagebox.showinfo("Saved",str(path),parent=self.win)
        Thread(target=work,daemon=True).start()
        poll()

    def close(self):
        if not self.busy:
            if self.job:
                self.win.after_cancel(self.job)
            self.win.destroy()
            if self.previous and self.previous.winfo_exists():
                self.previous.grab_set()

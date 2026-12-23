"""Pick corresponding 3D features and inspect a separate proposed registration."""
from dataclasses import replace
from pathlib import Path
from queue import SimpleQueue, Empty
from threading import Thread
from tkinter import filedialog, messagebox, simpledialog

from .launcher import FONT, INK, DIM, PAPER, WHITE, TEAL, WARN

DARK="#0c1e2a"
COLOURS=("#5deaca","#ffbf44")
KEYS=("fixed","moving")


class Matching:
    def __init__(self,app):
        self.app=app
        tk,ttk=app.tk,app.ttk
        self.page=page=app.views["Match points"]
        self.data=[]
        self.items=[]
        self.used=[]
        self.pairs=[]
        self.pending={}
        self.showing=False
        self.approved=None
        self.dirty=False
        self.key=None
        self.project=None
        self.last_folder=None
        self.drag=None
        self.result=SimpleQueue()
        self.generation=0
        self.drawing=False
        self.job=None
        self.drawn=-1
        self.photo=[None,None]
        self.scale=tk.BooleanVar()
        self.limit=tk.StringVar(value="0.10")
        self.link=tk.BooleanVar()
        self.metric=[tk.BooleanVar(),tk.BooleanVar()]
        top=app.frame(page,PAPER)
        top.pack(fill="x",pady=(0,6))
        app.label(top,"Match control points",15,INK,True).pack(side="left")

        def button(parent,text,fn,side="left",main=False):
            widget=app.button(parent,text,fn,TEAL if main else WHITE,WHITE if main else TEAL)
            widget.config(padx=8,pady=5)
            widget.pack(side=side,padx=2)
            return widget
        self.save_btn=button(top,"Save picks",self.save,"right")
        self.load_btn=button(top,"Load picks",self.restore,"right")
        button(top,"Fit views",self.reset,"right")
        button(top,"Top",lambda:self.reset(90),"right")
        tk.Checkbutton(top,text="Link views",variable=self.link,bg=PAPER,fg=INK,
                       activebackground=PAPER,font=(FONT,10)).pack(side="right",padx=4)
        foot=app.frame(page,PAPER)
        foot.pack(side="bottom",fill="x",pady=(7,0))
        self.accept_btn=button(foot,"Accept copy…",lambda:self.save(True),"right",True)
        self.review_btn=button(foot,"Preview correction",self.toggle,"right")
        app.label(foot,"Tolerance (m)",10,INK,True).pack(side="left")
        self.entry=ttk.Entry(foot,width=7,textvariable=self.limit)
        self.entry.pack(side="left",padx=6)
        self.solve=tk.Checkbutton(foot,text="Solve scale",variable=self.scale,command=self.change,
                bg=PAPER,fg=INK,font=(FONT,10),activebackground=PAPER)
        self.solve.pack(side="left")
        self.summary=app.label(page,"",10,INK,True)
        self.summary.pack(side="bottom",fill="x",pady=(6,0))
        bottom=app.frame(page)
        bottom.pack(side="bottom",fill="x",pady=(8,0))
        edits=app.frame(bottom)
        edits.pack(side="right",padx=5)
        self.edits=[button(edits,name,fn,"top") for name,fn in (
            ("Fit ↔ Check",self.swap),("Rename",self.rename),("Remove",self.remove),("Clear pick",self.cancel))]
        cols=("id","role","prior","final","vector")
        table=self.table=ttk.Treeview(bottom,columns=cols,show="headings",selectmode="browse",height=5)
        for k,title,width in zip(cols,("Pair","Use","Before (m)","After (m)","Offset X / Y / Z (m)"),(130,74,92,90,210)):
            table.heading(k,text=title,anchor="w")
            table.column(k,width=width,anchor="w",stretch=k in ("id","vector"),minwidth=50)
        bar=ttk.Scrollbar(bottom,command=table.yview)
        bar.pack(side="right",fill="y")
        table.config(yscrollcommand=bar.set)
        table.tag_configure("bad",foreground=WARN,background="#fff0e9")
        table.tag_configure("check",foreground=TEAL)
        table.pack(side="left",fill="both",expand=True)
        table.bind("<<TreeviewSelect>>",lambda e:self.markers())
        table.bind("<Double-1>",lambda e:self.rename())
        self.heads=[]
        self.menus=[]
        self.boards=[]
        self.openers=[]
        self.photo_buttons=[]
        self.confirms=[]
        self.sliders=[]
        body=app.frame(page,PAPER)
        body.pack(fill="both",expand=True)
        body.rowconfigure(0,weight=1)
        for i in range(2):
            body.columnconfigure(i,weight=1,uniform="panes")
            pane=app.frame(body,DARK)
            pane.grid(row=0,column=i,sticky="nsew",padx=(0,4) if i==0 else (4,0))
            h=app.frame(pane,DARK)
            h.pack(fill="x",padx=6,pady=5)
            title=app.label(h,("FIXED","MOVING")[i],10,COLOURS[i],True)
            title.pack(side="left",padx=5)
            self.heads.append(title)
            self.openers.append(button(h,"Open…",lambda n=i:self.browse(n),"right"))
            self.photo_buttons.append(button(h,"Photos…",lambda n=i:self.photographs(n),"right"))
            menu=ttk.Combobox(h,state="readonly",width=12)
            menu.pack(side="left",fill="x",expand=True,padx=5)
            menu.bind("<<ComboboxSelected>>",lambda e,n=i:self.choose(n))
            self.menus.append(menu)
            line=app.frame(pane,DARK)
            line.pack(fill="x",side="bottom",padx=5,pady=2)
            confirm=tk.Checkbutton(line,text="Metres",variable=self.metric[i],command=lambda n=i:self.units(n),
                        bg=DARK,fg=WHITE,selectcolor=DARK,activebackground=DARK,activeforeground=WHITE,
                        disabledforeground="#b7c9d3",font=(FONT,9))
            confirm.pack(side="right")
            self.confirms.append(confirm)
            app.label(line,"Cut",9,WHITE).pack(side="left",padx=4)
            slider=ttk.Scale(line,from_=0,to=95,length=82,command=lambda v,n=i:self.cut(n,v))
            slider.pack(side="left",fill="x",expand=True,padx=4)
            self.sliders.append(slider)
            for symbol,factor in (("−",.8),("+",1.25)):
                w=button(line,symbol,lambda f=factor,n=i:self.zoom(n,f))
                w.config(bg="#203e4d",fg=WHITE,pady=1)
            canvas=tk.Canvas(pane,bg=DARK,width=60,height=65,highlightthickness=0,cursor="crosshair")
            canvas.pack(fill="both",expand=True)
            self.boards.append(canvas)
            canvas.bind("<Configure>",lambda e:self.queue())
            canvas.bind("<ButtonPress-1>",lambda e,n=i:self.press(n,e))
            canvas.bind("<B1-Motion>",lambda e,n=i:self.motion(n,e))
            canvas.bind("<ButtonRelease-1>",lambda e,n=i:self.release(n,e))
            canvas.bind("<MouseWheel>",lambda e,n=i:self.zoom(n,1.15 if e.delta>0 else 1/1.15))
            if app.root.tk.call("tk","windowingsystem")=="x11":
                canvas.bind("<Button-4>",lambda e,n=i:self.zoom(n,1.15))
                canvas.bind("<Button-5>",lambda e,n=i:self.zoom(n,1/1.15))
        self.limit.trace_add("write",lambda *_:self.change())
        self.enable()

    def can_leave(self):
        return not self.dirty or messagebox.askyesno("Unsaved matches",
            "Discard the unsaved control-point edits?",parent=self.app.root)

    def note(self,text):
        self.app.note(str(text)[:116])

    def show(self,preferred=None):
        try:
            from . import preview,matching
        except ImportError as e:
            self.note(f"Check the Software tab. {e}")
            return
        info=self.app.loaded if not self.app.dirty else None
        key=info["sha256"] if info else "example"
        if self.data and self.key==key and (self.pairs or self.pending or self.showing or not info or any(i>1 for i in self.used)):
            self.queue()
            self.help()
            if preferred and preferred[1]!="example" and not self.pairs and not self.showing:
                self.preselect(preferred)
            return
        if self.data and not self.can_leave():
            self.app.show("Project")
            return
        self.project=info
        self.key=key
        self.data=[]
        self.drag=None
        if self.job:
            self.page.after_cancel(self.job)
            self.job=None
        self.dirty=False
        self.pairs=[]
        self.pending={}
        self.showing=False
        self.approved=None
        self.generation+=1
        self.enable()
        self.items=[("Practice · fixed","sample",None,False),("Practice · moving","sample",None,True)]
        def work():
            try:
                return preview.catalog(info,self.app.layout),None
            except Exception as exc:
                return [],str(exc)
        def done(answer):
            items,warning=answer
            self.items+=items
            self.used=[0,1]
            self.data=[matching.sample(False),matching.sample(True)]
            self.refresh_sources()
            self.reset(70)
            self.change()
            self.help()
            if preferred and preferred[1]!="example":
                self.preselect(preferred)
            elif items:
                self.note("Practice models shown. Choose fixed and moving results from the menus or open two files.")
            if warning:
                self.note(warning)
        self.app.launch("Checking project results for matching…",work,done)

    def preselect(self,item):
        if item not in self.items:
            self.items.append(item)
        side=1 if item[1] in ("sparse","mesh","fused") else 0
        self.choose(side,self.items.index(item))

    def help(self):
        if self.showing:
            self.note("Teal fixed · Amber moving · White projected overlap. Rotate to check depth. Only the moving copy changes.")
        elif self.pending:
            self.note("Pick the same feature on the "+("moving" if 0 in self.pending else "fixed")+" side. Clear pick cancels.")
        elif sum(d.kind=="sample" for d in self.data)==1:
            self.note("Replace the other practice model with a real input. Practice points cannot be used on real data.")
        else:
            self.note("Pick in 3D or use Photos for a registered model. First 3 pairs fit, then checks. Drag to orbit, scroll to zoom.")

    def refresh_sources(self):
        for i in range(2):
            self.menus[i].config(values=[o[0] for o in self.items])
            self.menus[i].current(self.used[i])
            self.metric[i].set(self.data[i].scene.units=="m")
        self.scale.set(self.data[1].scene.units!="m")

    def browse(self,i):
        path=filedialog.askopenfilename(parent=self.app.root,title="Open model or metric targets",
              filetypes=[("Model or targets",("*.ply","*.glb","*.csv")),("All files","*")])
        if path:
            p=Path(path).resolve()
            self.items.append((p.name,"file",p,None))
            self.choose(i,len(self.items)-1)

    def choose(self,i,index=None):
        from . import matching
        if index is None:
            index=self.menus[i].current()
        self.menus[i].current(self.used[i])
        if self.app.busy or self.showing or index==self.used[i] or not self.can_leave():
            return
        item=self.items[index]
        if i and item[1]=="audit":
            self.note("Raven is protected. Select it in the fixed panel.")
            return
        def work():
            try:
                return matching.load(item)
            except Exception as exc:
                return str(exc)
        def done(result):
            if isinstance(result,str):
                self.note(result)
                self.enable()
                return
            self.data[i]=result
            self.used[i]=index
            self.pending={}
            self.pairs=[]
            self.dirty=False
            self.refresh_sources()
            self.reset()
            self.change()
            self.help()
        self.app.launch("Checking geometry and source identity…",work,done)
        self.enable()

    def units(self,i):
        self.data[i].scene.units="m" if self.metric[i].get() else "units"
        if i:
            self.scale.set(not self.metric[i].get())
        self.change()

    def selected(self):
        ids=self.table.selection()
        return int(ids[0]) if ids and int(ids[0])<len(self.pairs) else None

    def cancel(self):
        self.pending={}
        self.change()
        self.help()

    def swap(self):
        i=self.selected()
        if i is not None and not self.showing:
            self.pairs[i]["role"]="check" if self.pairs[i]["role"]=="fit" else "fit"
            self.change(i)

    def rename(self):
        i=self.selected()
        if i is not None and not self.showing:
            name=simpledialog.askstring("Point identity","Rock, station or target ID",initialvalue=self.pairs[i]["id"],
                                        parent=self.app.root)
            if name:
                self.pairs[i]["id"]=name.strip()
                self.change(i)

    def remove(self):
        i=self.selected()
        if i is not None and not self.showing:
            self.pairs.pop(i)
            self.change(max(0,i-1))

    def change(self,selected=None):
        if not self.data:
            return
        from . import matching
        self.approved=None
        self.report=None
        self.dirty=bool(self.pairs or self.pending)
        fit=sum(p["role"]=="fit" for p in self.pairs)
        head=f"{fit} fit  ·  {len(self.pairs)-fit} check"
        try:
            self.report=r=matching.assess(self.data,self.pairs,float(self.limit.get()),self.scale.get())
            check="Need 2 checks" if len(self.pairs)-fit<2 else f"Check RMS {r['check_rms_m']:.3f} m"
            msg=f"{head}     {check}     Max {r['peak_m']:.3f} m     Scale {r['scale']:.5g}    "
            msg+=("Within tolerance" if r["passed"] else "Review")
            self.summary.config(text=msg,fg=TEAL if r["passed"] else WARN)
        except (ValueError,TypeError,KeyError) as e:
            self.summary.config(text=head+"     "+str(e)[:82],fg=INK)
        if selected is None:
            selected=self.selected()
        self.table.delete(*self.table.get_children())
        for j,p in enumerate(self.pairs):
            before=after=offset="—"
            tag=p["role"]
            if self.report:
                r=self.report
                if r["before_m"] is not None:
                    before=f"{r['before_m'][j]:.4f}"
                value=r["residuals_m"][p["id"]]
                after=f"{value:.4f}"
                if value>r["threshold_m"]:
                    tag="bad"
                offset="   ".join(f"{v:+.4f}" for v in r["offsets_m"][j])
            self.table.insert("","end",iid=str(j),tags=(tag,),
                        values=(p["id"],p["role"].title(),before,after,offset))
        if selected is not None and selected<len(self.pairs):
            self.table.selection_set(str(selected))
            self.table.see(str(selected))
        self.enable()
        self.markers()

    def enable(self):
        ready=bool(self.data) and not self.app.busy
        edit=ready and not self.showing
        for i in range(2):
            self.menus[i].configure(state="readonly" if edit else "disabled")
            self.openers[i].configure(state="normal" if edit else "disabled")
            self.photo_buttons[i].configure(state="normal" if edit and
                (self.data[i].kind in ("sample","sparse","mesh","fused") or
                 (self.data[i].kind=="file" and self.data[i].paths[0].suffix.lower()==".ply")) else "disabled")
            allow=edit and self.data[i].kind=="file" and self.data[i].paths[0].suffix.lower()==".ply"
            self.confirms[i].configure(state="normal" if allow else "disabled")
            self.sliders[i].configure(state="normal" if edit else "disabled")
        self.entry.configure(state="normal" if edit else "disabled")
        for ctrl in [self.load_btn,*self.edits]:
            ctrl.configure(state="normal" if edit else "disabled")
        self.solve.configure(state="normal" if edit and self.data[1].scene.units!="m" else "disabled")
        self.save_btn.configure(state="normal" if ready and self.pairs and not self.pending else "disabled")
        self.review_btn.configure(text="Edit pairs" if self.showing else "Preview correction",
                 state="normal" if ready and self.report and not self.pending else "disabled")
        self.accept_btn.configure(state="normal" if ready and self.approved and self.drawn==self.generation else "disabled")

    def toggle(self):
        from . import matching,viewport
        if not self.showing:
            if not self.report or self.pending:
                return
            a,b=[d.scene.xyz for d in self.data]
            corrected=matching.corrected(b,self.report)
            self.overlays=[(a,b),(a,corrected)]
            self.saved_views=self.views
            self.views=[viewport.View(cameras=False,yaw=-12,pitch=35)]*2
            if self.report["passed"]:
                self.approved=matching.draft(self.data,self.pairs,float(self.limit.get()),self.scale.get())
        else:
            self.views=self.saved_views
            self.approved=None
            self.overlays=None
        self.showing=not self.showing
        for i,head in enumerate(self.heads):
            head.config(text=(("BEFORE","AFTER") if self.showing else ("FIXED","MOVING"))[i])
        self.enable()
        self.queue()
        self.help()

    def reset(self,pitch=23):
        if self.data:
            from .viewport import View
            self.views=[View(cameras=False,yaw=0 if pitch==90 else -12,pitch=pitch)]*2
            if not self.showing:
                for ctrl in self.sliders:
                    ctrl.set(0)
            self.queue()

    def cut(self,i,value):
        if self.data and not self.showing:
            self.views[i]=replace(self.views[i],trim=int(float(value)))
            self.queue()

    def set_view(self,i,**options):
        if not self.data:
            return
        self.views[i]=replace(self.views[i],**options)
        if self.showing or self.link.get():
            self.views[1-i]=replace(self.views[1-i],**options)
        self.queue()

    def zoom(self,i,factor):
        if self.data:
            v=self.views[i]
            z=max(.12,min(80,v.zoom*factor))
            self.set_view(i,zoom=z,pan=tuple(k*z/v.zoom for k in v.pan))

    def press(self,i,e):
        if self.data and not self.app.busy:
            self.drag=(e.x,e.y,self.views[i],bool(e.state&1))

    def motion(self,i,e):
        if self.drag:
            x,y,v,pan=self.drag
            if pan:
                self.set_view(i,pan=(v.pan[0]+e.x-x,v.pan[1]+e.y-y))
            else:
                self.set_view(i,yaw=v.yaw+(e.x-x)*.6,pitch=max(-90,min(90,v.pitch+(e.y-y)*.6)))

    def release(self,i,e):
        if not self.drag:
            return
        x,y,_,_=self.drag
        self.drag=None
        if abs(x-e.x)+abs(y-e.y)>=4 or self.drawn!=self.generation:
            self.queue()
            return
        if not self.showing:
            self.choose_mark(i,(e.x,e.y))

    def photographs(self,i):
        from . import photopoint,photo_ui
        if self.showing or self.app.busy or not self.data:
            return
        ds=self.data[i]
        if ds.kind=="sample" and ds.photos is None:
            ds.photos=photopoint.practice(ds)
        def opened(group):
            if self.data and ds is self.data[i]:
                ds.photos=group
                self.photo_window=photo_ui.PhotoWindow(self,i)
        if ds.photos:
            return opened(ds.photos)
        if ds.kind=="file":
            ply=ds.paths[0]
            folder=ply.parent/"models"/ply.stem
            if not (ply.parent/"run.json").is_file():
                self.note("Choose a CaveFlow sparse PLY beside run.json or a registered result in the menu.")
                return
            if not folder.is_dir():
                folder=filedialog.askdirectory(parent=self.app.root,mustexist=True,
                    title="Select the camera folder models/"+ply.stem+" in the working directory")
                if not folder:
                    return
        else:
            folder=self.items[self.used[i]][3]
            ply=next(item[2] for item in self.items if item[1]=="sparse" and item[3]==folder)
        sources=[r["folder"] for r in (self.project or {}).get("sources",[])
                 if r["kind"]=="photo" and r["medium"]=="wet"]
        root=filedialog.askdirectory(parent=self.app.root,mustexist=True,
              title="Original photo folder for "+ply.name,initialdir=sources[0] if sources else str(ply.parent))
        if root:
            def prepare():
                ds.verify()
                group=photopoint.registered(ply,folder,root)
                if ds.kind!="file" and ds.scene.names!=sorted(group.frames):
                    raise ValueError("Camera group has changed. Reload the model.")
                ds.verify()
                return group
            self.app.launch("Checking registration and camera positions…",prepare,opened)

    def choose_mark(self,i,xy,mark=None):
        from .matching import pick,position
        import numpy as np
        if self.showing or self.app.busy or not self.data:
            return
        try:
            if mark is None:
                mark=pick(self.data[i],self.views[i],self.size(i),xy)
            pos=position(self.data[i],mark)
            for j,p in enumerate(self.pairs):
                if np.linalg.norm(pos-position(self.data[i],p[KEYS[i]]))<1e-9:
                    self.table.selection_set(str(j))
                    self.table.see(str(j))
                    self.note("That feature already belongs to "+p["id"]+". Remove the pair to pick it again.")
                    return
            self.pending[i]=mark
            if len(self.pending)==2:
                a,b=self.pending[0],self.pending[1]
                name=a.get("label") or b.get("label") or "Rock "+str(len(self.pairs)+1)
                if a.get("label") and b.get("label") and a["label"]!=b["label"]:
                    name=a["label"]+" / "+b["label"]
                if not name.isprintable() or name[0] in "=+-@":
                    name="Target "+name
                name=name[:88]
                serial=2
                key=name
                while key in {p["id"] for p in self.pairs}:
                    key=f"{name} ({serial})"
                    serial+=1
                role="fit" if sum(p["role"]=="fit" for p in self.pairs)<3 else "check"
                self.pairs.append(dict(id=key,role=role,fixed=a,moving=b))
                self.pending={}
            self.change(len(self.pairs)-1 if self.pairs else None)
            self.help()
            return True
        except ValueError as error:
            self.note(error)

    def size(self,i):
        c=self.boards[i]
        return (max(12,c.winfo_width()),max(12,c.winfo_height()))

    def queue(self):
        if not self.data:
            return
        self.generation+=1
        self.accept_btn.config(state="disabled")
        if not self.drawing:
            if self.job:
                self.page.after_cancel(self.job)
            self.job=self.page.after(16,self.draw)

    def draw(self):
        from . import viewport,preview
        import numpy as np
        self.job=None
        if not self.data or self.drawing:
            return
        self.drawing=True
        gen=self.generation
        sizes=[self.size(i) for i in range(2)]
        views=list(self.views)
        scenes=[d.scene for d in self.data]
        overlays=self.overlays if self.showing else None
        quick=bool(self.drag)
        scaled=self.scale.get()

        def draw_pair():
            try:
                result=[]
                for i,(s,v,size) in enumerate(zip(scenes,views,sizes)):
                    if overlays:
                        a,b=overlays[i]
                        bounds=preview.Scene(np.vstack([a.min(0),b.min(0),a.max(0),b.max(0)]))
                        if not scaled:
                            both=np.vstack([bounds.xyz,overlays[1-i][1].min(0),overlays[1-i][1].max(0)])
                            if np.linalg.norm(np.ptp(both,axis=0))<=4*np.linalg.norm(np.ptp(a,axis=0)):
                                bounds=preview.Scene(both)
                        project,scale=viewport.transform(bounds,v,size)
                        image=overlay(overlays[i],size,project,quick,scenes)
                    else:
                        project,_=viewport.transform(s,v,size)
                        image,_,scale=viewport.render(s,v,size,quick)
                    result.append((image,project,scale))
                self.result.put((gen,result))
            except Exception as exc:
                self.result.put((gen,str(exc) or type(exc).__name__))
        Thread(target=draw_pair,daemon=True).start()
        self.page.after(20,self.poll)

    def poll(self):
        from PIL import ImageTk
        try:
            gen,value=self.result.get_nowait()
        except Empty:
            self.page.after(20,self.poll)
            return
        self.drawing=False
        if gen!=self.generation:
            self.draw()
            return
        if isinstance(value,str):
            self.note(value)
            return
        self.drawn=gen
        self.projectors=[]
        for i,(image,project,scale) in enumerate(value):
            self.projectors.append(project)
            self.photo[i]=ImageTk.PhotoImage(image,master=self.boards[i])
            c=self.boards[i]
            c.delete("all")
            c.create_image(0,0,anchor="nw",image=self.photo[i])
            w,h=image.size
            unit=self.data[0 if self.showing else i].scene.units
            if self.showing and not i and self.scale.get():
                text="Raw frames · mixed units"
            else:
                text=f"{80/scale:.3g} {unit}"
                c.create_line(13,h-14,93,h-14,width=2,fill=WHITE)
            c.create_text(13,h-24,text=text,anchor="sw",fill=WHITE,font=(FONT,9))
        self.markers()
        self.enable()

    def markers(self):
        if not self.data or self.drawn!=self.generation:
            return
        from .matching import position,corrected
        from .viewport import visible
        import numpy as np
        for i,c in enumerate(self.boards):
            c.delete("marks")
            project=self.projectors[i]
            def dot(q,text,colour,active=False):
                x,y=q[:2]
                if not (0<=x<c.winfo_width() and 0<=y<c.winfo_height()):
                    return
                r=7 if active else 5
                c.create_oval(x-r,y-r,x+r,y+r,fill=DARK,outline=colour,width=2,tags="marks")
                if active:
                    c.create_oval(x-10,y-10,x+10,y+10,outline=WHITE,tags="marks")
                if text:
                    t=c.create_text(x+9,y-12,text=text[:20],anchor="w",font=(FONT,9,"bold"),
                                    fill=colour,tags="marks")
                    box=c.create_rectangle(*c.bbox(t),fill=DARK,outline="",tags="marks")
                    c.tag_lower(box,t)
            if self.showing:
                for j,pair in enumerate(self.pairs):
                    a,b=[position(d,pair[k]) for d,k in zip(self.data,KEYS)]
                    if i:
                        b=corrected(b,self.report)
                    p,q=project(np.stack([a,b]))
                    bad=i and self.report["residuals_m"][pair["id"]]>self.report["threshold_m"]
                    colour="#ff7077" if bad else WHITE
                    c.create_line(*p[:2],*q[:2],fill=colour,width=2,tags="marks")
                    dot(q,"",COLOURS[1])
                    dot(p,pair["id"],colour,j==self.selected())
                continue
            data=self.data[i]
            pts=project(data.scene.xyz) if self.views[i].trim else None
            clip=pts[:,2].max()-np.ptp(pts[:,2])*self.views[i].trim/100 if pts is not None else np.inf
            if data.anchors:
                q=project(data.scene.xyz[list(data.anchors)])
                ids=np.flatnonzero(visible(q,self.size(i),clip))
                for j in ids[:600]:
                    dot(q[j],data.labels[j] if len(ids)<65 else "",COLOURS[i])
            for j,pair in enumerate(self.pairs):
                q=project(position(data,pair[KEYS[i]])[None])[0]
                if q[2]<=clip:
                    dot(q,pair["id"],WHITE if pair["role"]=="fit" else "#f7ca69",j==self.selected())
            if i in self.pending:
                dot(project(position(data,self.pending[i])[None])[0],"Pick",COLOURS[i],True)

    def restore(self):
        if not self.data or self.app.busy or self.showing or not self.can_leave():
            return
        from .matching import restore
        f=filedialog.askopenfilename(parent=self.app.root,title="Open saved picks",filetypes=[("Matches","*.json")])
        if f:
            try:
                state=restore(self.data,Path(f))
                self.limit.set(str(state["limit_m"]))
                self.scale.set(state["solve_scale"])
                self.pairs=state["pairs"]
                self.pending={}
                self.change()
                self.dirty=False
                self.note("Picks restored. Review the current fit before accepting.")
            except Exception as e:
                self.note(e)

    def save(self,accept=False):
        from . import matching
        if self.app.busy or not self.data or not self.pairs or self.pending:
            return
        if accept:
            if not self.approved or not self.showing or self.drawn!=self.generation:
                return
            message=("Practice example. Save a separate synthetic alignment?" if self.data[0].kind=="sample" else
                    "Save the moving geometry in the fixed frame? Confirm stable targets, correct units and "
                    "independent checks. For dry and wet data, confirm the waterline tie and heading separately. "
                    "The originals and processing checkpoints stay unchanged.")
            if not messagebox.askyesno("Accept separate correction",message,parent=self.app.root):
                return
        try:
            limit=float(self.limit.get())
            layout=self.app.layout
            base=layout.output if layout else (Path(self.project["project"]) if self.project else Path.home())
            chosen=filedialog.askdirectory(parent=self.app.root,title="Choose a local results folder outside the sources",
                                          initialdir=str(base),mustexist=True)
            if not chosen:
                return
            protected=[]
            if self.project:
                protected=[r["folder"] for r in self.project["sources"]]
                protected.append(Path(self.project["project"])/"guided")
            if layout:
                protected.extend([layout.output/"guided",layout.source])
            path=matching.save(chosen,self.data,self.pairs,limit,self.scale.get(),
                               self.approved if accept else None,layout,protected)
            self.dirty=False
            self.last_folder=path
            self.note("Saved "+path.name+" in "+str(path.parent))
            if accept:
                self.items.append(("Accepted · "+path.name,"file",path/"aligned.glb",None))
                for menu in self.menus:
                    menu.config(values=[item[0] for item in self.items])
                messagebox.showinfo("Separate correction saved",
                    f"Open aligned.glb in 3D preview. The transform, matches and residuals are in\n{path}",
                    parent=self.app.root)
        except Exception as e:
            self.app.error(e)


def overlay(clouds,size,project,quick,scenes):
    """Independent point masks. Coincidence in projection is not a 3D check."""
    import numpy as np
    from PIL import Image,ImageFilter
    from .viewport import visible,BG,MINT,GOLD,mesh
    w,h=size
    flag=np.zeros((h,w),"u1")
    tone=np.zeros((h,w),dtype="f4")
    for index,pts in enumerate(clouds):
        step=max(1,len(pts)//50000) if quick else 1
        p=project(pts[::step])
        faces=scenes[index].faces
        if not quick and faces is not None and len(faces)<=80000:
            img=Image.new("RGB",size)
            mesh(img,p,np.full((len(p),3),235,"u1"),faces,np.inf,False)
            light=np.asarray(img)[:,:,0]
            mask=(light>0).astype("u1")
            tone+=light/255
        else:
            xy=p[visible(p,size,np.inf),:2].astype(int)
            mask=np.zeros_like(flag)
            mask[xy[:,1],xy[:,0]]=1
            if len(pts)<200000:
                mask=np.asarray(Image.fromarray(mask).filter(ImageFilter.MaxFilter(5 if len(pts)<500 else 3)))
            tone+=mask
        flag+=mask*(index+1)
    tone[flag==3]*=.5
    tone[flag==0]=1
    return Image.fromarray((np.array([BG,MINT,GOLD,(227,242,245)],"u1")[flag]*tone[:,:,None]).astype("u1"))

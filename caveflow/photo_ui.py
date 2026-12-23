"""Original image picker with an independently rotatable view of the camera rays."""
from dataclasses import replace
from tkinter import messagebox

import numpy as np
from PIL import Image, ImageTk

from . import photopoint, photo_track, viewport
from .launcher import FONT, INK, DIM, PAPER, WHITE, TEAL, WARN
from .match_ui import DARK, KEYS
from .photo_rank_ui import Ranking

GOLD="#ffca65"
MINT="#5deaca"
SKY="#83c9ff"


class PhotoWindow:
    def __init__(self,owner,side):
        self.owner,self.side=owner,side
        app=owner.app
        tk,ttk=app.tk,app.ttk
        self.ds=owner.data[side]
        self.group=self.ds.photos
        self.names=sorted(self.group.frames)
        self.marks={}
        self.auto=tk.BooleanVar(value=True)
        self.candidate=None
        self.source=None
        self.seed_image=None
        self.index=None
        self.edited=False
        self.view=viewport.View(cameras=False)
        self.img=self.result=self.drag=None
        self.zoom=1.
        self.pan=np.zeros(2)
        self.win=w=tk.Toplevel(app.root)
        w.title("CaveFlow  /  Photo control")
        w.configure(bg=PAPER)
        w.geometry(f"{min(1230,w.winfo_screenwidth()-45)}x{min(790,w.winfo_screenheight()-110)}")
        w.minsize(810,530)
        if app.root.winfo_viewable():
            w.transient(app.root)
        w.protocol("WM_DELETE_WINDOW",self.close)

        head=app.frame(w,PAPER)
        head.pack(fill="x",padx=14,pady=10)
        app.label(head,"Match in photographs",15,INK,True).pack(side="left")
        from . import tag_ui
        self.tag_button=app.button(head,"AprilTags…",lambda:tag_ui.open_review(self))
        self.tag_button.pack(side="right",padx=6)
        app.label(head,KEYS[side].upper()+"   /   "+self.ds.title[:26],10,TEAL,True).pack(side="left",padx=14)
        self.editing=app.label(head,"New point",10,DIM)
        self.editing.pack(side="right")
        footer=app.frame(w,PAPER)
        footer.pack(side="bottom",fill="x",padx=14,pady=(6,12))
        self.use=app.button(footer,"Use 3D point",self.apply,TEAL,WHITE)
        self.use.pack(side="right")
        self.copy=app.button(footer,"Copy XYZ",self.copy_xyz,WHITE,TEAL)
        self.copy.pack(side="right",padx=(7,7))
        app.button(footer,"Cancel",self.close,WHITE,TEAL).pack(side="right",padx=7)
        self.summary=app.label(footer,"",10,INK,True)
        self.summary.config(justify="left",wraplength=575)
        self.summary.pack(side="left",fill="x",expand=True)
        footer.bind("<Configure>",lambda e:self.summary.config(wraplength=max(300,e.width-365)))
        self.tip=app.label(w,"",10,DIM)
        self.tip.pack(side="bottom",fill="x",padx=14,pady=5)
        body=app.frame(w,PAPER)
        body.pack(fill="both",expand=True,padx=14)
        body.rowconfigure(0,weight=1)
        body.columnconfigure(0,weight=1)
        body.columnconfigure(1,weight=0,minsize=320)
        left=app.frame(body,DARK)
        left.grid(row=0,column=0,sticky="nsew",padx=(0,10))
        right=app.frame(body,WHITE)
        right.grid(row=0,column=1,sticky="nsew")
        top=app.frame(left,DARK)
        top.pack(fill="x",padx=7,pady=6)
        def btn(parent,text,action):
            b=app.button(parent,text,action,"#203e4d",WHITE)
            b.config(padx=8,pady=4)
            b.pack(side="right",padx=2)
        btn(top,"Next",lambda:self.step(1))
        btn(top,"Prev",lambda:self.step(-1))
        tk.Checkbutton(top,text="Suggest",variable=self.auto,command=self.track,
                       font=(FONT,10),fg=WHITE,bg=DARK,selectcolor=DARK,activeforeground=MINT,
                       activebackground=DARK).pack(side="right",padx=3)
        self.title=app.label(top,"",10,WHITE,True)
        self.title.config(width=10)
        self.title.pack(side="left",fill="x",expand=True,padx=5)
        tools=app.frame(left,DARK)
        tools.pack(fill="x",side="bottom",padx=7,pady=7)
        btn(tools,"Clear mark",self.clear)
        btn(tools,"Fit",self.fit)
        btn(tools,"+",lambda:self.magnify(1.6))
        btn(tools,"−",lambda:self.magnify(1/1.6))
        self.px=app.label(tools,"",9,MINT)
        self.px.config(width=4)
        self.px.pack(side="left",fill="x",expand=True,padx=4)
        strip=app.frame(left,"#132f40")
        strip.pack(fill="x",side="bottom")
        self.detail=tk.Canvas(strip,width=176,height=86,bg=strip["bg"],highlightthickness=0)
        self.detail.pack(side="left",padx=(6,0),pady=3)
        actions=app.frame(strip,strip["bg"])
        actions.pack(side="right",padx=6)
        self.confirm=app.button(actions,"Confirm",self.accept_suggestion,TEAL,WHITE)
        self.confirm.pack(fill="x",pady=2)
        self.skip=app.button(actions,"Dismiss",self.dismiss,"#254658",WHITE)
        self.skip.pack(fill="x",pady=2)
        self.explain=app.label(strip,"",9,WHITE)
        self.explain.config(justify="left",width=1,wraplength=175)
        self.explain.pack(fill="x",expand=True,side="left",padx=5)
        strip.bind("<Configure>",lambda e:self.explain.config(wraplength=max(112,e.width-310)))
        self.canvas=c=tk.Canvas(left,width=10,height=10,bg=DARK,highlightthickness=0,cursor="crosshair")
        c.pack(fill="both",expand=True)
        c.bind("<Configure>",lambda e:self.paint())
        c.bind("<ButtonPress-1>",lambda e:setattr(self,"drag",(e.x,e.y,self.pan.copy())))
        c.bind("<B1-Motion>",self.move)
        c.bind("<ButtonRelease-1>",self.release)
        c.bind("<MouseWheel>",lambda e:self.magnify(1.3 if e.delta>0 else 1/1.3,e))
        c.bind("<Button-4>",lambda e:self.magnify(1.3,e))
        c.bind("<Button-5>",lambda e:self.magnify(1/1.3,e))
        line=app.frame(right,DARK)
        line.pack(fill="x")
        btn(line,"Reset",self.reset)
        app.label(line,"3D  /  Camera rays",10,WHITE,True).pack(side="left",padx=10,pady=8)
        self.model=v=tk.Canvas(right,width=320,height=60,bg=DARK,highlightthickness=0)
        v.pack(fill="both",expand=True)
        v.bind("<Configure>",lambda e:self.draw_model())
        v.bind("<ButtonPress-1>",lambda e:setattr(self,"orbit",(e.x,e.y,self.view)))
        v.bind("<B1-Motion>",self.rotate)
        self.xyz=app.label(right,"",9,TEAL,True)
        self.xyz.pack(fill="x",padx=7,pady=5)
        self.ranking=Ranking(self,right)
        self.all_panel=app.frame(right,WHITE)
        self.all_panel.pack(fill="x")
        table=app.frame(self.all_panel,WHITE)
        table.pack(fill="x")
        self.list=ttk.Treeview(table,columns=("file","fit","held"),show="headings",height=5,selectmode="browse")
        scroll=ttk.Scrollbar(table,command=self.list.yview)
        scroll.pack(side="right",fill="y")
        self.list.configure(yscrollcommand=scroll.set)
        self.list.pack(fill="x",expand=True)
        for field,label,size in (("file","Photograph",158),("fit","Fit px",58),("held","Omit px",70)):
            self.list.heading(field,text=label,anchor="w")
            self.list.column(field,width=size,anchor="w",minwidth=45)
        self.list.tag_configure("fail",foreground=WARN,background="#fff0e9")
        self.list.tag_configure("ok",foreground=TEAL)
        for i,n in enumerate(self.names):
            self.list.insert("","end",iid=str(i),values=(n,"",""))
        self.list.bind("<<TreeviewSelect>>",self.switch)
        app.label(self.all_panel,"Omit  ·  error with this photo held out",9,DIM).pack(padx=6,pady=5)
        self.picklist=ttk.Combobox(right,state="readonly",width=20)
        self.previous=[(-1,"New point")]
        if "photo" in owner.pending.get(side,{}):
            self.previous.append((-2,"Pending mark"))
        for j,pair in enumerate(owner.pairs):
            if "photo" in pair[KEYS[side]]:
                self.previous.append((j,"Edit  /  "+pair["id"]))
        self.picklist.config(values=[label for j,label in self.previous])
        self.picklist.pack(fill="x",padx=8,pady=(2,9))
        self.picklist.bind("<<ComboboxSelected>>",self.recall)
        self.choice=0
        self.picklist.current(0)
        self.ranking.show(False)
        self.recall()
        w.grab_set()

    def discard(self):
        return not self.edited or messagebox.askyesno("Photo marks","Discard these unsaved photo edits?",parent=self.win)

    def close(self):
        if self.discard():
            self.win.destroy()

    def recall(self,event=None):
        if not self.discard():
            self.picklist.current(self.choice)
            return
        self.choice=self.picklist.current()
        self.edited=False
        j,label=self.previous[self.choice]
        self.editing.config(text=label[:30])
        saved=self.owner.pending.get(self.side) if j==-2 else self.owner.pairs[j][KEYS[self.side]] if j>=0 else None
        self.marks=dict(saved["photo"]["pixels"]) if saved else {}
        self.plate=saved["photo"].get("plate") if saved else None
        if self.plate:
            self.editing.config(text=self.plate["label"])
        self.assisted=dict(saved["photo"].get("confirmed",{})) if saved else {}
        self.source=next((n for n in self.marks if n not in self.assisted),None)
        self.seed_image=None
        self.dismissed=set()
        self.select(self.names.index(self.source or next(iter(self.marks))) if self.marks else 0)
        self.update()

    def step(self,n):
        self.select((self.index+n)%len(self.names))

    def switch(self,event):
        sel=self.list.selection()
        if sel and int(sel[0])!=self.index:
            self.select(int(sel[0]))

    def select(self,i):
        self.index=i
        self.name=self.names[i]
        self.list.selection_set(str(i))
        self.list.see(str(i))
        self.title.config(text=f"{i+1} / {len(self.names)}    {self.name}")
        self.img=None
        self.problem=""
        try:
            self.img=self.group.original(self.name)
        except Exception as exc:
            self.problem=str(exc)
        if self.img is not None and self.name==self.source:
            self.seed_image=self.img
        self.fit()
        self.track()
        self.update()

    def track(self):
        self.candidate=None
        self.track_message=""
        if (self.auto.get() and self.img is not None and self.source and
                self.name not in self.marks and self.name not in self.dismissed):
            try:
                if self.seed_image is None:
                    self.seed_image=self.group.original(self.source)
                self.candidate=photo_track.suggest(self.group.frames[self.source],
                    self.group.frames[self.name],self.seed_image,self.img,self.marks[self.source])
            except (ValueError,OSError,np.linalg.LinAlgError) as exc:
                self.track_message=str(exc)
        self.compare()
        self.paint()
        self.ranking.sync()

    def accept_suggestion(self):
        c=self.candidate
        if c and self.name not in self.marks and self.auto.get():
            self.mark(c.xy,c)

    def dismiss(self):
        if self.candidate:
            self.dismissed.add(self.name)
        elif self.name in self.dismissed:
            self.dismissed.remove(self.name)
        elif self.name in self.marks and self.name not in self.assisted:
            self.source=self.name
            self.seed_image=self.img
            self.dismissed.clear()
        self.track()

    def compare(self):
        canvas=self.detail
        canvas.delete("all")
        self.thumbs=[]
        def patch(x,img,uv,title,col):
            if img is not None and uv is not None:
                u,v=uv
                scale=max(1.,max(img.size)/1800)
                crop=img.transform((82,64),Image.Transform.AFFINE,
                                    (scale,0,u-41*scale,0,scale,v-32*scale),Image.Resampling.BILINEAR)
                self.thumbs.append(ImageTk.PhotoImage(crop,master=canvas))
                canvas.create_image(x,33,image=self.thumbs[-1])
                for dx,dy in ((1,0),(-1,0),(0,1),(0,-1)):
                    canvas.create_line(x+dx*4,33+dy*4,x+dx*11,33+dy*11,fill=col,width=2)
            else:
                canvas.create_rectangle(x-41,1,x+41,65,fill=DARK,outline="")
            canvas.create_text(x,76,text=title,fill=col,font=(FONT,9))
        c=self.candidate
        current=self.marks.get(self.name)
        patch(42,self.seed_image,self.marks.get(self.source),
              "Source "+str(self.names.index(self.source)+1) if self.source else "Source",MINT)
        patch(130,self.img,c.xy if c else current,"Proposed" if c else "Marked" if current else "View",
              SKY if c else MINT)
        self.confirm.config(state="normal" if c else "disabled")
        self.skip.config(text="Dismiss" if c else "Retry" if self.name in self.dismissed else "Set source",
             state="normal" if self.auto.get() and self.img is not None and
             (c or self.name in self.dismissed or (current and self.name!=self.source and
              self.name not in self.assisted)) else "disabled")
        if c:
            msg=(f"Blue diamond   ·   Return error {c.roundtrip:.2f} px\n"
                 "Confirm, click to correct, or dismiss.")
        elif not self.auto.get():
            msg="Manual picking. Suggestions are off."
        elif current:
            msg=("Confirmed suggestion." if self.name in self.assisted else
                 "Source marked." if self.name==self.source else "Manually marked.")
            msg+=" Choose a ranked view." if self.source else " Choose another view."
        elif self.name in self.dismissed:
            msg="Dismissed. Click to mark or choose Retry."
        elif self.track_message:
            msg=self.track_message+". Mark manually or try another view."
        else:
            msg="Mark a fixed feature, then choose Next to look for it."
        self.explain.config(text=msg,fg=SKY if c else WHITE)

    def fit(self):
        self.pan=np.zeros(2)
        self.zoom=1.
        self.paint()

    def magnify(self,factor,e=None):
        if self.img is None:
            return
        z=max(1.,min(self.zoom*factor,64.))
        anchor=np.array([e.x,e.y]) if e else self.mid
        self.pan=anchor-self.mid+(self.pan+self.mid-anchor)*z/self.zoom
        self.zoom=z
        self.paint()

    def move(self,e):
        if self.drag:
            x,y,p=self.drag
            if abs(x-e.x)+abs(y-e.y)>3:
                self.pan=p+[e.x-x,e.y-y]
                self.paint()

    def release(self,e):
        if self.drag and self.img is not None:
            x,y,_=self.drag
            if abs(x-e.x)+abs(y-e.y)<=3:
                uv=(np.array([e.x+.5,e.y+.5])-self.offset)/self.factor
                if ((uv>=0)&(uv<self.img.size)).all():
                    self.mark(uv)
        self.drag=None

    def manual(self):
        if self.plate:
            self.plate=None
            self.editing.config(text="Edited point")

    def mark(self,uv,candidate=None):
        if self.img is not None:
            self.manual()
            self.dismissed.discard(self.name)
            self.assisted.pop(self.name,None)
            if candidate:
                self.assisted[self.name]=dict(source=self.source,seed=list(self.marks[self.source]),
                    original=self.group.hashes[self.source],correlation=candidate.correlation,
                    roundtrip_px=candidate.roundtrip)
            elif self.source is None or self.source==self.name:
                self.source=self.name
                self.seed_image=self.img
                self.dismissed.clear()
            self.marks[self.name]=list(map(float,uv))
            self.edited=True
            self.track()
            self.update()
            if len(self.marks)>=3:
                self.ranking.show(False)
                self.list.see(str(self.index))

    def clear(self):
        if self.name in self.marks:
            self.manual()
            del self.marks[self.name]
            self.assisted.pop(self.name,None)
            if self.source==self.name:
                self.source=None
                self.seed_image=None
                self.dismissed.clear()
            elif self.source:
                self.dismissed.add(self.name)
            self.edited=True
            self.track()
            self.update()

    def paint(self):
        c=self.canvas
        w,h=max(1,c.winfo_width()),max(1,c.winfo_height())
        c.delete("all")
        if self.img is None:
            c.create_text(w/2,h/2,text=self.problem,fill=GOLD,width=max(80,w-60))
            self.px.config(text="Unavailable")
            return
        self.mid=np.array([w,h])/2
        self.factor=min(w/self.img.width,h/self.img.height)*self.zoom
        extent=np.array(self.img.size)*self.factor/2
        self.pan=np.clip(self.pan,-extent,extent)
        self.offset=self.mid+self.pan-extent
        # Sample only the viewport, even at high magnification.
        s=1/self.factor
        image=self.img.transform((w,h),Image.Transform.AFFINE,(s,0,-self.offset[0]*s,0,s,-self.offset[1]*s),
                                 Image.Resampling.BILINEAR,fillcolor=viewport.BG)
        self.picture=ImageTk.PhotoImage(image,master=c)
        c.create_image(0,0,image=self.picture,anchor="nw")
        uv=self.marks.get(self.name)
        if self.candidate:
            x,y=np.asarray(self.candidate.xy)*self.factor+self.offset
            for size,col in ((5,DARK),(2,SKY)):
                c.create_polygon(x,y-14,x+14,y,x,y+14,x-14,y,fill="",outline=col,width=size)
            c.create_oval(x-2,y-2,x+2,y+2,fill=SKY,outline=DARK)
        if self.result and uv is not None:
            pred=self.group.frames[self.name].project(np.array(self.result["xyz"]))
            x,y=pred*self.factor+self.offset
            c.create_oval(x-9,y-9,x+9,y+9,outline=GOLD,width=2)
        if uv is not None:
            x,y=np.array(uv)*self.factor+self.offset
            for width,col in ((4,DARK),(2,MINT)):
                for dx,dy in ((0,1),(0,-1),(1,0),(-1,0)):
                    c.create_line(x+3*dx,y+3*dy,x+14*dx,y+14*dy,width=width,fill=col)
        self.px.config(text=f"{self.zoom:.1f}×   "+(f"{uv[0]:.1f}, {uv[1]:.1f} px" if uv else "Click to mark"))

    def reset(self):
        self.view=viewport.View(cameras=False)
        self.draw_model()

    def rotate(self,e):
        x,y,v=self.orbit
        self.view=replace(v,yaw=v.yaw+(e.x-x)*.6,pitch=max(-90,min(90,v.pitch+(e.y-y)*.6)))
        self.draw_model()

    def draw_model(self):
        from .preview import Scene
        c=self.model
        w,h=max(1,c.winfo_width()),max(1,c.winfo_height())
        data=self.ds.scene
        step=max(1,len(data.xyz)//22000)
        names=list(dict.fromkeys([*self.marks,self.name]))
        centres=np.array([self.group.frames[n].centre for n in names])
        points=data.xyz[::step]
        target=np.array(self.result["xyz"]) if self.result else None
        bounds=np.vstack([points,centres] if target is None else [points,centres,target])
        proj,_=viewport.transform(Scene(bounds),self.view,(w,h))
        im=Image.new("RGB",(w,h),viewport.BG)
        rgb=data.rgb[::step] if data.rgb is not None else np.tile([120,180,190],(len(points),1))
        im=viewport.cloud(im,proj(points),rgb,np.inf,1)
        c.delete("all")
        self.cloud=ImageTk.PhotoImage(im,master=c)
        c.create_image(0,0,image=self.cloud,anchor="nw")
        for name,(x,y,_) in zip(names,proj(centres)):
            colour=GOLD if name==self.name else MINT
            if name in self.marks:
                frame=self.group.frames[name]
                try:
                    ray=frame.rotation.T@frame.lens.ray(self.marks[name])
                    length=np.linalg.norm(target-frame.centre) if target is not None else np.linalg.norm(points.mean(0)-frame.centre)
                    end=proj((frame.centre+length*ray)[None])[0,:2]
                    c.create_line(x,y,*end,fill=colour,width=2 if name==self.name else 1)
                except ValueError:
                    pass
            c.create_rectangle(x-4,y-4,x+4,y+4,fill=colour,outline=DARK)
            c.create_text(x+6,y-7,text=str(self.names.index(name)+1),fill=colour,anchor="w",font=(FONT,9))
        if target is not None:
            x,y,_=proj(target[None])[0]
            c.create_oval(x-6,y-6,x+6,y+6,outline=WHITE,width=2)

    def update(self):
        count=len(self.marks)
        self.result=None
        message="Mark one fixed feature in at least three photos from different positions."
        if count>=2:
            try:
                self.result=r=photopoint.solve(self.group.frames,self.marks)
                message=f"{count} views   ·   {r['angle_deg']:.1f}° spread   ·   Max {max(r['errors_px'].values()):.2f} px"
                message+="\n"+("Two views only. Add a third to check depth." if count==2 else
                    f"Worst omitted view {max(r['held_out_px'].values()):.2f} px   ·   "+
                    ("Checks passed" if r["passed"] else "Check marks or add another angle"))
            except (ValueError,np.linalg.LinAlgError) as e:
                message=str(e)
        ok=self.result and self.result["passed"] and not self.problem
        self.use.config(state="normal" if ok else "disabled")
        self.summary.config(text=message,fg=TEAL if ok else WARN if count>=3 else INK)
        self.copy.config(state="normal" if ok else "disabled")
        self.xyz.config(text="XYZ   "+("   ".join(f"{k:.5g}" for k in self.result["xyz"])+"  "+self.ds.scene.units
                             if self.result else "Awaiting a second view" if count<2 else "Check the marked views"))
        self.ranking.hint()
        for i,n in enumerate(self.names):
            a=self.result["errors_px"].get(n) if self.result else None
            b=self.result["held_out_px"].get(n) if self.result else None
            tag="fail" if (a or 0)>photopoint.MAX_PX or (b or 0)>2*photopoint.MAX_PX else "ok" if n in self.marks else ""
            self.list.item(str(i),tags=(tag,),values=(("✓ " if n in self.marks else "")+n,
                          f"{a:.2f}" if a is not None else "—",f"{b:.2f}" if b is not None else "—"))
        self.paint()
        self.draw_model()

    def copy_xyz(self):
        try:
            self.group.verify(set(self.marks)|{v["source"] for v in self.assisted.values()})
            xyz=self.group.mark(self.marks)["photo"]["result"]["xyz"]
            self.win.clipboard_clear()
            self.win.clipboard_append("\t".join(f"{x:.12g}" for x in xyz))
            self.tip.config(text="Copied X, Y and Z in the selected model frame ("+self.ds.scene.units+").")
        except Exception as e:
            self.summary.config(text=str(e),fg=WARN)
            self.use.config(state="disabled")
            self.copy.config(state="disabled")

    def apply(self):
        try:
            if not self.result or not self.result["passed"] or self.problem:
                return
            self.group.verify(set(self.marks)|{v["source"] for v in self.assisted.values()})
            mark=self.group.mark(self.marks,self.assisted,self.plate)
            j=self.previous[self.choice][0]
            if j==-1 and self.side in self.owner.pending and not messagebox.askyesno(
                    "Replace pending point","Replace the existing pending point on this side?",parent=self.win):
                return
            if j>=0:
                self.owner.pairs[j][KEYS[self.side]]=mark
                self.owner.change(j)
            elif not self.owner.choose_mark(self.side,None,mark):
                self.summary.config(text="Point already in use. Review the existing pair.",fg=WARN)
                return
            self.win.destroy()
        except Exception as e:
            self.summary.config(text=str(e),fg=WARN)
            self.use.config(state="disabled")

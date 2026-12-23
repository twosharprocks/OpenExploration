"""Review a single deployment before sending a centre to the photo picker."""
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Event, Thread
from tkinter import filedialog, messagebox, simpledialog

from PIL import ImageTk

from . import tag_tri
from .launcher import PAPER, WHITE, INK, TEAL, DIM, WARN


def run(queue,stop,group,args):
    def progress(i,n):
        if stop.is_set():
            raise InterruptedError
        queue.put(("progress",(i,n)))
    try:
        if args:
            report=tag_tri.review(group,*args,progress)
        else:
            group,report=tag_tri.practice(progress)
        queue.put(("done",(group,report)))
    except Exception as exc:
        queue.put(("error",str(exc)))


def open_review(p):
    try:
        tag_tri.opencv()
    except ValueError as e:
        messagebox.showinfo("AprilTags",str(e),parent=p.win)
        return
    args=None
    if p.group.example is None:
        paths=[]
        for prompt in ("Choose the plate calibration registry","Choose the completed deployment log"):
            name=filedialog.askopenfilename(title=prompt,parent=p.win,filetypes=[("CSV","*.csv")])
            if not name:
                return
            paths.append(Path(name))
        deployment=simpledialog.askstring("Fixed placement","Deployment ID for these photographs",parent=p.win)
        if not deployment:
            return
        args=(*paths,deployment,p.ds.scene.units=="m")
    if p.ranking.timer or p.ranking.worker:
        p.ranking.cancel()
        p.ranking.key=None
    p.tag_window=Review(p,args)


class Review:
    def __init__(self,p,args):
        self.p=p
        self.report=None
        self.stop=Event()
        self.queue=SimpleQueue()
        app=p.owner.app
        tk,ttk=app.tk,app.ttk
        self.win=w=tk.Toplevel(p.win)
        w.title("CaveFlow  /  AprilTag review")
        w.configure(bg=PAPER)
        w.geometry(f"{min(970,w.winfo_screenwidth()-50)}x{min(660,w.winfo_screenheight()-90)}")
        w.minsize(780,510)
        w.protocol("WM_DELETE_WINDOW",self.close)
        if p.win.winfo_viewable():
            w.transient(p.win)
        top=app.frame(w,PAPER)
        top.pack(fill="x",padx=16,pady=10)
        app.label(top,"Survey plates",16,INK,True).pack(side="left")
        app.label(top,args[2] if args else "Synthetic example   /   OE-003 printed 25% larger",
                  10,TEAL,True).pack(side="left",padx=16)
        foot=app.frame(w,PAPER)
        foot.pack(side="bottom",fill="x",padx=16,pady=12)
        self.use=app.button(foot,"Review centre in Photos",self.use_mark,TEAL,WHITE)
        self.use.pack(side="right")
        self.use.config(state="disabled")
        self.exit=app.button(foot,"Stop",self.close)
        self.exit.pack(side="right",padx=10)
        app.label(foot,"Inspection only. No camera or scale changes.",9,DIM).pack(side="left")
        self.info=app.label(w,"Reading registered originals…",10,INK,True)
        self.info.config(wraplength=720,justify="left")
        self.info.pack(fill="x",padx=16,pady=4)
        self.bar=ttk.Progressbar(w)
        self.bar.pack(fill="x",padx=16,pady=6)
        table=app.frame(w,WHITE)
        table.pack(fill="x",padx=16,pady=5)
        fields=("Plate","Clear views","Omit px","m / unit","vs peers","vs metre","Decision")
        self.rows=r=ttk.Treeview(table,columns=fields,show="headings",height=6,selectmode="browse")
        s=ttk.Scrollbar(table,command=r.yview)
        s.pack(side="right",fill="y")
        r.config(yscrollcommand=s.set)
        r.pack(fill="x",expand=True)
        for f,size in zip(fields,(85,95,85,100,85,85,125)):
            r.heading(f,text=f,anchor="w")
            r.column(f,width=size,anchor="w")
        r.tag_configure("review",foreground=WARN)
        r.bind("<<TreeviewSelect>>",self.details)
        self.detail=app.label(w,"",10,INK)
        self.detail.config(justify="left",wraplength=735)
        self.detail.pack(fill="x",padx=16,pady=6)
        self.views=[]
        strip=app.frame(w,PAPER)
        strip.pack(fill="both",expand=True,padx=16)
        for i in range(4):
            col=app.frame(strip,PAPER)
            col.grid(row=0,column=i,sticky="nsew")
            strip.columnconfigure(i,weight=1,uniform="views")
            name=app.label(col,"",9,TEAL,True)
            name.pack(fill="x")
            im=app.label(col,"")
            im.pack()
            self.views.append((name,im))
        w.grab_set()
        Thread(target=run,args=(self.queue,self.stop,p.group,args),daemon=True).start()
        self.timer=w.after(50,self.poll)

    def close(self):
        self.stop.set()
        if self.timer:
            self.win.after_cancel(self.timer)
        self.win.destroy()
        self.p.win.grab_set()
        self.p.ranking.sync()

    def poll(self):
        self.timer=None
        try:
            while True:
                kind,value=self.queue.get_nowait()
                if kind=="progress":
                    i,n=value
                    self.info.config(text=f"{'Detecting' if i<n//2 else 'Verifying'}   {i%(n//2)+1} / {n//2}")
                    self.bar.config(value=i,maximum=n)
                    continue
                self.exit.config(text="Close")
                self.bar.pack_forget()
                if kind=="error":
                    self.info.config(text=value,fg=WARN)
                else:
                    self.group,self.report=value
                    self.show()
                return
        except Empty:
            self.timer=self.win.after(60,self.poll)

    def show(self):
        doc=self.report
        plates=doc["plates"]
        text=f"{len(plates)} plates   /   {len(doc['excluded'])} excluded detections"
        if doc["median_m_per_unit"] is not None:
            text+=f"   /   Median {doc['median_m_per_unit']:.5f} m per model unit"
        if doc["account"]["outstanding"]:
            text+="   /   Recovery outstanding in log"
        self.info.config(text=text)
        for k,q in sorted(plates.items()):
            def value(field,fmt):
                return format(q[field],fmt) if field in q else "—"
            self.rows.insert("","end",iid=k,values=(k,len(q["views"]),value("worst_omitted_px",".2f"),
                value("m_per_unit",".5f"),value("vs_others_pct","+.1f")+"%" if "vs_others_pct" in q else "—",
                value("size_error_pct","+.1f")+"%" if "size_error_pct" in q else "—",
                q["status"]),tags=("review",) if q["status"].startswith("Review") else ())
        if plates:
            self.rows.selection_set(sorted(plates)[0])
        else:
            self.detail.config(text="No registered plate IDs found. Check this component and the image resolution.")

    def details(self,event):
        if not self.rows.selection():
            return
        key=self.rows.selection()[0]
        q=self.report["plates"][key]
        self.use.config(state="disabled")
        text=q.get("reason","Check the same fixed placement in each view. Peer comparison omits this plate.")
        if "best" in q:
            text+=f"   •   {len(q['best'])} selected views"
        self.detail.config(text=text,fg=INK)
        names=q.get("best",sorted(q["views"]))
        for j,(title,im) in enumerate(self.views):
            title.config(text="")
            im.config(image="")
            im.image=None
            if j>=len(names):
                continue
            n=names[j]
            view=q["views"][n]
            x,y=view["pixel"]
            radius=max(max(abs(a-x),abs(b-y)) for a,b in view["corners"])*1.4
            try:
                with self.group.original(n) as img:
                    crop=img.crop((x-radius,y-radius,x+radius,y+radius))
                    crop.thumbnail((148,148))
                    im.image=ImageTk.PhotoImage(crop)
                    im.config(image=im.image)
                    title.config(text=f"{j+1}   {n[-19:]}")
            except Exception as exc:
                self.detail.config(text=str(exc),fg=WARN)
                return
        if not self.report["synthetic"] and q["status"] in ("Tie only","Measured"):
            self.use.config(state="normal")

    def use_mark(self):
        p=self.p
        key=self.rows.selection()[0]
        if not messagebox.askyesno("Check placement",f"Use {key} from this fixed placement? Check for reflections and movement. This replaces unsaved photo marks.",parent=self.win):
            return
        try:
            marks,plate=tag_tri.transfer(self.report,key)
            self.group.verify(marks)
            self.group.mark(marks,plate=plate)
        except Exception as exc:
            self.detail.config(text=str(exc),fg=WARN)
            return
        self.close()
        p.choice=0
        p.picklist.current(0)
        p.source=p.seed_image=None
        p.dismissed=set()
        p.assisted={}
        p.marks,p.plate=marks,plate
        p.edited=True
        p.auto.set(False)
        p.editing.config(text=key)
        p.ranking.show(False)
        p.select(p.names.index(next(iter(marks))))

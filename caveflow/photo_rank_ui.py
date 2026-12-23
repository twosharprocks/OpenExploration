"""Background view selection for the photograph picker."""
from queue import SimpleQueue, Empty
from threading import Thread, Event

from . import photo_rank
from .launcher import INK, TEAL, WHITE, DIM, WARN, PAPER


class Ranking:
    def __init__(self, picker, parent):
        self.p = picker
        app = picker.owner.app
        self.key = self.timer = self.worker = None
        self.stopped = False
        self.rows = []
        self.found = {}
        self.checked = set()
        self.failed = {}
        self.notice = ""
        self.edge = False
        self.active = False
        self.bar = bar = app.frame(parent,PAPER)
        bar.pack(fill="x")
        def button(text,fn):
            w = app.button(bar,text,fn,PAPER,TEAL)
            w.config(padx=7,pady=5)
            w.pack(side="left",padx=1)
            return w
        self.all = button("All photos",lambda:self.show(False))
        self.best = button("Best views",lambda:self.show(True))
        self.more = button("More",self.action)
        self.panel = panel = app.frame(parent,WHITE)
        table = app.frame(panel,WHITE)
        table.pack(fill="both",expand=True)
        self.list = tree = app.ttk.Treeview(table,columns=("name","angle","detail","fit"),
                    show="headings",height=5,selectmode="browse")
        scroll = app.ttk.Scrollbar(table,command=tree.yview)
        scroll.pack(side="right",fill="y")
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(fill="both",expand=True)
        for k,title,width in (("name","Photograph",129),("angle","Angle",51),
                              ("detail","Detail",54),("fit","Match",55)):
            tree.column(k,width=width,anchor="w",minwidth=34,stretch=k=="name")
            tree.heading(k,text=title,anchor="w")
        tree.tag_configure("top",background="#e2f5ef",foreground=TEAL)
        tree.bind("<<TreeviewSelect>>",self.open)
        self.status = app.label(panel,"",9,DIM)
        self.status.config(width=1)
        self.status.pack(fill="x",padx=5,pady=4)
        self.status.bind("<Button-1>",self.details)
        picker.win.bind("<Destroy>",self.destroy,add="+")

    def destroy(self,event):
        if event.widget == self.p.win:
            self.cancel()

    def cancel(self):
        if self.timer is not None:
            self.p.win.after_cancel(self.timer)
            self.timer = None
        if self.worker:
            self.stop.set()
            self.worker = None

    def show(self,active):
        self.active = bool(active and self.key)
        a,b = (self.best,self.all) if self.active else (self.all,self.best)
        a.config(bg=TEAL,fg=WHITE)
        b.config(bg=PAPER,fg=TEAL)
        self.p.all_panel.pack_forget()
        self.panel.pack_forget()
        chosen = self.panel if self.active else self.p.all_panel
        chosen.pack(fill="x",before=self.p.picklist)
        self.hint()

    def hint(self):
        if self.active:
            text = "Angle · nearest marked ray     Detail · texture and exposure     Match · image correlation     Click a row to inspect"
        else:
            text = "Click to mark or replace   ·   Drag to pan   ·   Scroll to zoom   ·   Teal cross = pick   ·   Gold ring = reprojection"
        self.p.tip.config(text=text)

    def key_for_point(self):
        p = self.p
        if p.auto.get() and p.source in p.marks:
            return p.choice,p.source,tuple(p.marks[p.source])
        return None

    def sync(self):
        new = self.key_for_point()
        if new != self.key:
            self.cancel()
            self.key = new
            self.checked.clear()
            self.found.clear()
            self.failed.clear()
            self.notice = ""
            self.edge = False
            self.stopped = False
            self.show(bool(new))
            if new:
                self.timer = self.p.win.after(180,self.start)
        self.refresh()

    def remaining(self):
        return set(self.p.names)-self.checked-set(self.p.marks)-self.p.dismissed

    def start(self):
        self.timer = None
        if not self.key or not self.remaining():
            self.refresh()
            return
        self.notice = ""
        self.stopped = False
        p = self.p
        self.events = SimpleQueue()
        self.stop = Event()
        # A fresh worker receives no Tk widgets. It never mutates the picker's image.
        self.worker = Thread(target=photo_rank.scan,daemon=True,
              args=(p.group,p.source,tuple(p.marks[p.source]),p.seed_image,p.ds.scene.xyz,
                    set(p.names)-self.remaining(),self.stop,self.events))
        self.worker.start()
        self.poll()

    def poll(self):
        self.timer = None
        while self.worker:
            try:
                kind,name,value = self.events.get_nowait()
            except Empty:
                break
            if kind=="done":
                self.worker = None
            elif kind=="edge":
                self.edge = True
            elif kind=="error":
                self.notice = value
            else:
                self.checked.add(name)
                if kind=="unavailable":
                    self.failed[name] = value
                elif value is not None:
                    self.found[name] = value
        if self.worker:
            self.timer = self.p.win.after(65,self.poll)
        self.refresh()

    def refresh(self):
        pending = bool(self.timer or self.worker)
        self.best.config(state="normal" if self.key else "disabled")
        self.more.config(text="Stop" if pending else "Done" if self.edge else "More" if self.remaining() else "Retry" if self.failed else "Done",
                         state="normal" if self.key and not self.edge and (pending or self.remaining() or self.failed) else "disabled")
        # Preserve the visible order while reading a batch so a click stays on its row.
        if not pending or not self.key or not self.checked:
            try:
                self.rows = photo_rank.rank(self.p.group.frames,self.p.marks,self.found.values(),self.p.dismissed) if self.key else []
            except ValueError as exc:
                self.rows = []
                self.notice = str(exc)
        else:
            self.rows = [r for r in self.rows if r.name not in self.p.marks and r.name not in self.p.dismissed]
        self.list.delete(*self.list.get_children())
        for j,row in enumerate(self.rows):
            self.list.insert("","end",iid=str(self.p.names.index(row.name)),tags=("top" if not j else "",),
                values=(f"{j+1}   {row.name}",f"{row.angle:.1f}°",
                        "High" if row.detail>=.65 else "Mid" if row.detail>=.30 else "Low",
                        f"{row.correlation:.2f}"))
        count = len(self.checked)
        text = (f"Searching…  {count} checked" if pending else
                f"{len(self.rows)} ranked  ·  {count} checked" if self.rows else
                "No strong matches. Try All photos.")
        if self.stopped:
            text = "Stopped  ·  "+text
        if self.edge:
            text = "Near edge. Pick a different source."
        if self.failed:
            text = f"{len(self.failed)} unavailable  ·  Click for details"
        if self.notice:
            text = "Search issue  ·  Click for details"
        issue = bool(self.failed or self.notice)
        self.status.config(text=text,fg=WARN if issue else INK,cursor="hand2" if issue else "")
        self.best.config(text="Best views"+(" !" if issue else f" ({len(self.rows)})" if self.key else ""))

    def details(self,event):
        from tkinter import messagebox
        if self.notice or self.failed:
            messagebox.showwarning("Photo search",self.notice+"\n"+"\n".join(
                n+" — "+s for n,s in self.failed.items()),parent=self.p.win)

    def open(self,event):
        ids = self.list.selection()
        if ids:
            self.p.select(int(ids[0]))

    def action(self):
        if self.timer or self.worker:
            self.cancel()
            self.stopped = True
            self.refresh()
        elif self.key:
            self.show(True)
            if not self.remaining():
                self.checked.difference_update(self.failed)
                self.failed.clear()
            self.start()

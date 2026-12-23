"""Metric A2 map editions. Inputs are already oriented and reviewed in metres."""
from pathlib import Path
import hashlib
import json
import math
import re
import numpy as np
from PIL import Image, ImageOps
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from . import profiles
from .sheet import project, entrance_label
from .model import read_ply


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def denominator(value, limit=None):
    if not math.isfinite(value) or value <= 0:
        raise ValueError("Missing metric extent")
    if limit is not None:
        if not math.isfinite(limit) or limit < value - 1e-6:
            raise ValueError(f"Scale would clip map content. Need denominator >= {value:.2f}")
        return limit
    return max(1, math.ceil(value / (10 ** (math.floor(math.log10(value))-1))) *
               10 ** (math.floor(math.log10(value))-1))


def projection(xyz, colors, faces, view):
    # The depth buffer keeps the surface nearest the viewer.
    axes, depth = {"plan": ([0,1], xyz[:,2]), "west": ([1,2], xyz[:,0]),
                   "north": ([0,2], -xyz[:,1])}[view]
    uv = xyz[:, axes]
    lo, hi = uv.min(0), uv.max(0)
    if not np.isfinite(uv).all() or np.any(hi<=lo):
        raise ValueError("Surface must span both image axes")
    px = 4000 / max(hi-lo)
    w, h = np.ceil((hi-lo)*px).astype(int)+6
    xy = (uv-[lo[0],hi[1]])*[px,-px]+3
    image = project(xy, depth, colors, faces, int(w), int(h))
    return image, [lo[0]-3/px,hi[1]-(h-3)/px,lo[0]+(w-3)/px,hi[1]+3/px]


def flat(im, bg="white"):
    base = Image.new("RGB", im.size, bg)
    base.paste(im, mask=im.getchannel("A") if "A" in im.getbands() else None)
    return base


def load(path, model=None):
    root = path.parent
    hashes = {}

    def asset(p):
        target = root / p
        hashes[str(p)] = digest(target)
        return target

    cfg = json.loads(asset(path.name).read_bytes())
    if cfg.get("format")=="caveflow-design-1":
        cfg["region"]=str(cfg.get("north","")).capitalize()+" north"
        cfg["section_note"]="Model intersections only" if model is not None and model[2] is not None else "Sampled points only"
    if "preset" in cfg:
        p = asset(cfg["preset"])
        preset = json.loads(p.read_bytes())
        for k in ("logo", "compass"):
            if k in preset:
                preset[k] = str(p.parent / preset[k])
        cfg = {**preset, **cfg}
    style = cfg["style"].lower()
    if style not in ("portrait", "landscape", "cegsa", "cegsa-printable", "soggy-wombats"):
        raise ValueError("Choose portrait, landscape, cegsa-printable or soggy-wombats")
    sw = style in ("landscape", "soggy-wombats")
    cfg["style"] = "cegsa-printable" if style == "cegsa" else style
    if style == "portrait":
        cfg.setdefault("organisation", "")
    elif style == "landscape":
        cfg.setdefault("website", cfg.get("organisation", ""))
    if cfg.get("north") not in ("true","grid","magnetic","approximate"):
        raise ValueError("Declare the orientation of +Y before generating a north-up sheet")
    if not cfg["title"].strip() or not cfg["author"].strip():
        raise ValueError("Title and author are required")
    if "entrance" in cfg:
        cfg["gps"] = entrance_label(cfg["entrance"]).replace(" approx.", "")
    else:
        cfg["gps"] = ""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*",cfg.get("stem","Map")):
        raise ValueError("Use a simple filename stem")
    if "surface_m" in cfg:
        if model is not None:
            raise ValueError("Specify just one surface")
        model = read_ply(asset(cfg["surface_m"]))

    def photo(key):
        target = asset(cfg[key])
        with Image.open(target) as im:
            result = im.convert("RGBA" if im.mode in ("P","RGBA","LA") else "RGB")
            if im.format == "JPEG" and im.mode == "RGB":
                result.info["original_jpeg"] = str(target)
            return result

    layers = {k:photo(k) for k in ("logo","compass","context","dry_plan","relief") if k in cfg}
    cuts = []
    if model is not None:
        if "plan" in cfg or "scene" in cfg or "elevation" in cfg:
            raise ValueError("Use either a surface or registered layers")
        xyz, colors, faces = model
        if colors is None:
            colors = np.tile(np.array([128,128,128],dtype="u1"),(len(xyz),1))
        view = "north" if np.ptp(xyz[:,0])>np.ptp(xyz[:,1]) else "west"
        layers["plan"], bounds = projection(xyz, colors, faces, "plan")
        layers["elevation"], el = projection(xyz, colors, faces, view)
        cfg["elevation_title"] = "Looking "+view
        cfg["elevation_top_m"] = el[3]
        cfg["elevation_width_m"] = el[2]-el[0]
        if not cfg.get("sections"):
            for axis, at, data in profiles.suggest(xyz, faces):
                cuts.append((axis,at,data,""))
    else:
        bounds = cfg["bounds_m"]
        for k in ("plan","scene","elevation"):
            if k in cfg:
                layers[k] = photo(k)
        if "scene" in layers and layers["scene"].size != layers["plan"].size:
            raise ValueError("Register scene and isolated plan to the same pixel grid")
    x,y,X,Y = map(float,bounds)
    img = layers["plan"]
    if (not np.isfinite(bounds).all() or x>=X or y>=Y or
            abs(img.width*(Y-y)/(X-x)-img.height)>1.01):
        raise ValueError("Check metric plan bounds and pixel aspect ratio")
    cfg["bounds_m"] = [x,y,X,Y]
    for s in cfg.get("sections",[]):
        axis,at = s.get("axis",1),s["at_m"]
        if axis not in (0,1) or not np.isfinite(at):
            raise ValueError("Bad section plane")
        if model is not None:
            lo,hi = s.get("limits_m", [bounds[1-axis],bounds[3-axis]])
            data = profiles.cut(xyz,axis,at,(lo,hi),s.get("half_m",.06),faces)
        else:
            data = np.load(asset(s["samples"]),allow_pickle=False)
        cuts.append((axis,at,data,s.get("name","")))
    if not 1 <= len(cuts) <= 4:
        raise ValueError("Supply 1 to 4 supported sections. Use the review proof for missing coverage")
    for axis,at,data,_ in cuts:
        if (data.ndim not in (2,3) or data.shape[1:] not in ((2,), (2,2))
                or len(data)<2 or not np.isfinite(data).all()
                or np.ptp(data.reshape(-1,2),axis=0).min()<=0):
            raise ValueError(f"Insufficient section coverage at {at} m")
    if "elevation" in layers and not 0 < cfg["elevation_width_m"] < math.inf:
        raise ValueError("Supply a metric elevation width")
    if "elevation" not in layers:
        raise ValueError("The colour sheet needs a whole-cave elevation")
    if not sw and ("dry_plan" in layers or "relief" in layers):
        raise ValueError("Separate dry and relief insets require the landscape style")
    return cfg, layers, cuts, hashes


class Page:
    def __init__(self, path, cfg, bw, sw):
        self.w,self.h = (594,420) if sw else (420,594)
        self.bw,self.sw = bw,sw
        self.c = c = Canvas(str(path),pagesize=(self.w*mm,self.h*mm),invariant=1,pageCompression=1)
        c.scale(mm,mm)
        c.setTitle(cfg["title"]+" | "+("B&W" if bw else "Colour"))
        c.setAuthor(cfg["author"])

    def box(self,x,y,w,h,g=1):
        self.c.setFillGray(g)
        self.c.rect(x,self.h-y-h,w,h,fill=1,stroke=0)

    def text(self,x,y,t,size=4,bold=False,align="left",g=0,width=None,halo=False):
        c = self.c
        font = "Helvetica-Bold" if bold else "Helvetica"
        t.encode("cp1252")
        if width:
            size = min(size,width/max(.001,c.stringWidth(t,font,1)))
        if size < 2.4:
            raise ValueError("Shorten text: "+t)
        x -= c.stringWidth(t,font,size)*{"left":0,"right":1,"center":.5}[align]
        c.saveState()
        c.setFillGray(g)
        c.setFont(font,size)
        if halo:
            c.setStrokeGray(1-g)
            c.setLineWidth(1.15)
            c.setLineJoin(1)
            b = c.beginText(x,self.h-y)
            b.setTextRenderMode(2)
            b.textOut(t)
            b.setTextRenderMode(0)
            c.drawText(b)
        c.drawString(x,self.h-y,t)
        c.restoreState()

    def line(self,x,y,X,Y,g=0,lw=.3):
        self.c.setStrokeGray(g)
        self.c.setLineWidth(lw)
        self.c.line(x,self.h-y,X,self.h-Y)

    def image(self,im,x,y,w,h,fit=False):
        if fit:
            s = min(w/im.width,h/im.height)
            x,y = x+(w-im.width*s)/2,y+(h-im.height*s)/2
            w,h = im.width*s,im.height*s
        if self.bw:
            im = ImageOps.grayscale(flat(im) if "A" in im.getbands() else im)
        src = None if self.bw else im.info.get("original_jpeg")
        self.c.drawImage(ImageReader(src or im),x,self.h-y-h,w,h,mask="auto")

    def clip(self,x,y,w,h):
        self.c.saveState()
        p = self.c.beginPath()
        p.rect(x,self.h-y-h,w,h)
        self.c.clipPath(p,stroke=0)

    def ruler(self,x,y,den,width,n=5,white=False):
        # Largest pleasant interval that fits the reserved physical width.
        limit = width*den/(1000*n)
        unit = 10**math.floor(math.log10(limit))
        step = max(u*unit for u in (1,2,2.5,5) if u*unit<=limit)
        d = 1000*step/den
        for i in range(n):
            self.box(x+d*i,y,d,2.05,i%2)
        for i in range(n+1):
            self.text(x+i*d,y+6.3,f"{i*step:g}",3.1,align="center",g=int(white))
        self.text(x+n*d+4,y+6.3,"m",3.1,g=int(white))
        for v in (0,2.05):
            self.line(x,y+v,x+n*d,y+v,int(white),.22)
        for v in (0,n*d):
            self.line(x+v,y,x+v,y+2.05,int(white),.22)
        return dict(metres=n*step,mm=n*d,top_mm=y)

    def header(self,cfg,layers,den):
        mid = self.w/2
        grade = "ASF Grade "+str(cfg["grade"]) if cfg.get("grade") else ""
        info = "    |    ".join(filter(None,[cfg.get("region"),cfg["gps"],"" if self.sw else grade]))
        if "logo" in layers:
            self.image(layers["logo"],9,5,33,32,True)
        if "compass" in layers:
            self.image(layers["compass"],self.w-47,5,32,32,True)
        else:
            x = self.w-27
            self.text(x,11,"N",5,True,"center")
            for end,h in [(x-2,19),(x+2,19),(x,33)]:
                self.line(x,14,end,h,0,.7)
        if self.sw:
            self.text(46,17,cfg.get("website","soggywombats.com.au"),4.9,True,width=86)
            self.text(46,24,"© "+cfg["author"],4,width=86)
            self.text(mid,21,cfg["title"],17,False,"center",width=300)
            self.text(mid,29,info,4.5,align="center",width=300)
            self.text(mid,35,f'{cfg.get("plan_title","Plan")}   |   1:{den:g} at A2   |   For reference only - not for navigation',3.9,align="center")
            self.text(510,14,grade,4,align="center")
            return self.ruler(481,21,den,58)
        self.text(47,18,cfg.get("organisation","CEGSA"),5.45,True,width=60)
        self.text(47,25,"Map by "+cfg["author"],4.1,width=60)
        self.text(mid,19,cfg["title"],16.7,True,"center",width=201)
        self.text(mid,29,info,4.55,align="center",width=210)
        if self.bw:
            self.line(10,43,410,43,.2,.4)

    def pin(self,pt,name,offset,right=False,small=False,light=False,colour=None):
        x,y = pt
        X,Y = x+offset[0],y+offset[1]
        g = int(not (self.bw or light))
        end = X+(2 if right else -2)
        for k,w in [(1-g,1.05),(g,.45)]:
            self.line(x,y,end,Y-1.4,k,w)
        self.c.setLineWidth(.55)
        self.c.setStrokeGray(g)
        self.c.setFillGray(1-g)
        if not self.bw:
            self.c.setFillColor(colour or "#21b8c2")
        self.c.circle(x,self.h-y,1.65,fill=1,stroke=1)
        for i,s in enumerate(name.split("\n")):
            size = 3.6 if small or i else 4.5
            self.text(X,Y+i*5,s,size,not i,"right" if right else "left",g,halo=True)

    def keys(self,cuts,project_xy):
        records = []
        for i,(axis,at,data,name) in enumerate(cuts):
            col = data.reshape(-1,2)[:,0]
            ends = [[u,at] if axis else [at,-u] for u in [col.min(),col.max()]]
            a,b = [project_xy(*e) for e in ends]
            code = "ABCD"[i]
            self.c.saveState()
            self.c.setDash(2,1.1)
            for gray,width in ((int(not self.bw),1.25),(int(self.bw),.52)):
                self.line(*a,*b,gray,width)
            self.c.restoreState()
            for k,(x,y) in enumerate([a,b]):
                dx,dy = (4.3,0) if axis else (0,4.3)
                x,y = x+dx*(2*k-1),y+dy*(2*k-1)
                self.c.setStrokeGray(0)
                self.c.setFillGray(1)
                self.c.setLineWidth(.38)
                self.c.circle(x,self.h-y,3.05,fill=1)
                self.text(x,y+1.25,code+"'"*k,3.55,True,"center")
            records.append(dict(key=code,axis=axis,at_m=at,ends_m=ends,ends_mm=[a,b],
                                samples=len(data),title=name))
        return records

    def sections(self,cuts,box,requested,artwork,note=None):
        x,y,w,h = box
        big = self.bw
        strip = self.sw
        self.box(x,y,w,h)
        x,y,w,h = x+4,y+3,w-8,h-6
        top = 18 if big else 10
        rw = w/len(cuts) if strip else w
        rh = (h-top-8)/(1 if strip else len(cuts))
        ww = rw-(9 if big or strip else 45)
        hh = rh-(13 if big or strip else 4)
        spans = [np.ptp(d.reshape(-1,2),axis=0) for _,_,d,_ in cuts]
        den = denominator(max(max(a/ww,b/hh) for a,b in spans)*1000,requested)
        self.text(x,y+5,"Cross sections",6.6 if big else 5.1,True)
        dirs = {a for a,_,_,_ in cuts}
        view = ("Looking "+("north" if next(iter(dirs)) else "east")+"    |    ") if len(dirs)==1 else ""
        self.text(x if big else x+w,y+(12 if big else 5),view+f"1:{den:g} at A2",4.2 if big else 3.7,
                  align="left" if big else "right")
        if big:
            self.ruler(x+w-68,y+3,den,60,3)
        for i,(axis,at,data,name) in enumerate(cuts):
            left = x+(rw*i if strip else 0)
            t = y+top+(0 if strip else rh*i)
            self.line(left,t,left+rw,t,.46,.23)
            s = "ABCD"[i]
            self.text(left+1,t+6,s+" - "+s+"'",4.5 if big else 3.8,True)
            if len(dirs)>1:
                name = (name+"  " if name else "")+("Looking north" if axis else "Looking east")
            if big or strip:
                self.text(left+19,t+6,name,4.45 if big else 3.75,width=rw-22)
                cx,cy = left+rw/2,t+rh/2+4.5
            else:
                self.text(left+1,t+13,name,3.7,width=35)
                cx,cy = left+rw/2+18,t+rh/2
            for k,d in enumerate("WE" if axis else "NS"):
                self.text(cx+(ww/2+1)*(2*k-1),cy,d,3.15,True,"center",.32)
            a = data.reshape(-1,2)
            mid = (a.min(0)+a.max(0))/2
            xy = (data-mid)*1000/den + [cx,self.h-cy]
            c = self.c
            c.setStrokeGray(.075)
            c.setLineCap(1)
            if artwork[i]:
                c.saveState()
                c.setLineJoin(1)
                c.setStrokeGray(0)
                c.setLineWidth(.78 if big else .54)
                for stroke in artwork[i]:
                    line = (stroke-mid)*1000/den + [cx,self.h-cy]
                    path = c.beginPath()
                    path.moveTo(*line[0])
                    for pt in line[1:]:
                        path.lineTo(*pt)
                    c.drawPath(path)
                c.restoreState()
                continue
            c.setLineWidth(.56 if big else .39)
            for block in range(0,len(xy),5000):
                p = c.beginPath()
                for item in xy[block:block+5000]:
                    if xy.ndim==2:
                        p.moveTo(*item)
                        p.lineTo(item[0]+.001,item[1])
                    else:
                        p.moveTo(*item[0])
                        p.lineTo(*item[1])
                c.drawPath(p)
        self.line(x,y+h-8,x+w,y+h-8,.45)
        caption = note or ("Rock outlines from measured sections" if any(artwork) else
                           "Measured rock surfaces")
        self.text(x,y+h-2,caption,3.6,g=.2,width=w if big else w-50)
        if not big:
            self.ruler(x+w-44,y+h-6.9,den,36,2)
        return den

    def elevation(self,cfg,img,box,requested):
        x,y,w,h = box
        self.box(*box)
        width = cfg["elevation_width_m"]
        height = width*img.height/img.width
        den = denominator(max(width/(w-20),height/(h-10))*1000,requested)
        self.text(x+7,y+7,"Whole cave",4.9,True)
        self.text(x+41,y+7,cfg.get("elevation_title","Looking west"),4)
        self.text(x+w-9,y+7,f"1:{den:g} at A2",3.85,align="right")
        self.line(x+6,y+9,x+w-6,y+9,.6)
        a,b = width*1000/den,height*1000/den
        left,top = x+(w-a)/2,y+10+(h-10-b)/2
        self.image(img,left,top,a,b)
        if "elevation_top_m" in cfg:
            z = cfg["elevation_top_m"]
            spacing = height/7
            unit = 10**math.floor(math.log10(spacing))
            dz = min(k*unit for k in (1,2,5,10) if k*unit>=spacing)
            ticks = np.arange(math.ceil((z-height)/dz),math.floor(z/dz)+1)*dz
            self.text(x+10,top+4,"m",3,True,align="right")
            for tick in ticks:
                yp = top+(z-tick)*1000/den
                if yp > top+8:
                    self.text(x+11,yp+1,f"{tick:g}",3,align="right")
                    self.line(x+12,yp,x+14,yp)
            self.line(x+14,top+7,x+14,top+b-1,.4)
        for pin in cfg.get("elevation_pins",[]):
            u,v = pin["uv"]
            self.pin([left+u*a,top+v*b],pin["text"],pin["offset_mm"],pin.get("right"),True,True,pin.get("colour"))
        return den

    def context(self,cfg,im,box):
        x,y,w,h = box
        self.box(x,y,w,h)
        self.text(x+3,y+6.5,cfg.get("context_title","Valley and cliff face"),4.65,True,width=w-6)
        f = min((w-4)/im.width,(h-11)/im.height)
        a,b = im.width*f,im.height*f
        l,t = x+(w-a)/2,y+9+(h-11-b)/2
        self.image(im,l,t,a,b)
        for pin in cfg.get("context_pins",[]):
            u,v = pin["uv"]
            self.pin([l+a*u,t+b*v],pin["text"],pin["offset_mm"],pin.get("right"),True,colour=pin.get("colour"))

    def build(self,cfg,layers,cuts,artwork):
        sw,bw = self.sw,self.bw
        name = "landscape" if sw else "print" if bw else "colour"
        opts = cfg.get(name,{})
        x,y,X,Y = cfg["bounds_m"]
        isolated = layers["plan"]
        if "A" in isolated.getbands():
            ink = isolated.getchannel("A")
        else:
            ink = ImageOps.invert(isolated.convert("L"))
        rect = ink.getbbox()
        if rect is None:
            raise ValueError("Empty isolated plan")
        l,t,r,b = rect
        unit = (X-x)/isolated.width
        ex,ny = x+(l+r)*unit/2,Y-(b+t)*unit/2
        width,height = (r-l)*unit,(b-t)*unit
        # Reserve the full section column before fitting the cave. In a wide
        # portrait plan use the top of the sheet and put the insets below.
        wide = width/height > .85 and not sw
        context = "context" in layers
        if sw:
            panel = (6,39,582,77)
            frame = (12,126,411 if context or "relief" in layers else 570,175)
        elif wide:
            frame = (10,56,400,181) if bw else (16,56,388,156)
            panel = (229 if context and not bw else 13,246,179 if context and not bw else 394,250 if not bw else 312)
        elif bw:
            frame,panel = (15,50,200,518),(227,51,186,348)
        else:
            frame = (11,54,230,447)
            panel = (252,178 if context else 102,157,173)
        den = (opts["plan"] if "origin_mm" in opts else
               denominator(max(width/frame[2],height/frame[3])*1000,opts.get("plan")))
        if not 0 < den < math.inf:
            raise ValueError("Invalid plan scale")
        k = 1000/den
        ox,oy = opts.get("origin_mm",[frame[0]+frame[2]/2-ex*k,frame[1]+frame[3]/2+ny*k])
        def xy(e,n):
            return [ox+e*k,oy-n*k]
        low,high = (48,315) if sw else (44,571 if bw else 513)
        corner = xy(x+l*unit,Y-t*unit)
        end = xy(x+r*unit,Y-b*unit)
        if corner[0]<0 or end[0]>self.w or corner[1]<low or end[1]>high:
            raise ValueError("Cave outside printable plan")
        def overlaps(box):
            l,t,w,h = box
            u,v = xy(x,Y)
            f = k*unit
            crop = (max(0,math.floor((l-u)/f)),max(0,math.floor((t-v)/f)),
                    min(ink.width,math.ceil((l+w-u)/f)),min(ink.height,math.ceil((t+h-v)/f)))
            return crop[0]<crop[2] and crop[1]<crop[3] and ink.crop(crop).getbbox()
        if overlaps(panel):
            raise ValueError("Plan would overlap section column")
        bar = self.header(cfg,layers,den)
        self.clip(0,low,self.w,high-low)
        if not bw:
            self.box(0,low,self.w,high-low,.205)
        img = isolated if bw else layers.get("scene",isolated)
        if not bw and "scene" not in layers and "A" not in img.getbands():
            # An opaque registered plan must use paper white outside the cave.
            img = img.convert("RGBA")
            img.putalpha(img.convert("L").point(lambda v: 0 if v==255 else 255))
        self.image(img,*xy(x,Y),k*(X-x),k*(Y-y))
        records = self.keys(cuts,xy)
        for pin in cfg.get("pins",[]):
            self.pin(xy(*pin["en_m"]),pin["text"],pin.get(name+"_mm",pin["offset_mm"]),pin.get("right"),colour=pin.get("colour"))
        self.c.restoreState()
        sec = self.sections(cuts,panel,opts.get("sections"),artwork,cfg.get("section_note"))
        el = None
        if bw:
            self.text(64,580.7,f"Plan   1:{den:g} at A2",4.85,True,width=49)
            bar = self.ruler(118,578,den,77)
        elif sw:
            if context:
                self.context(cfg,layers["context"],(433,121,154,90 if "relief" in layers else 188))
            if "relief" in layers:
                self.box(433,215,154,94)
                self.text(437,222,cfg.get("relief_title","Floor elevation"),4.3,True)
                self.image(layers["relief"],436,225,148,81,True)
            if "dry_plan" in layers:
                self.text(8,325,"Dry cave plan",4.6,True)
                im = layers["dry_plan"]
                d = denominator(max(cfg["dry_width_m"]/200,cfg["dry_width_m"]*im.height/im.width/81)*1000)
                self.text(211,325,f"1:{d:g} at A2",3.7,align="right")
                a = cfg["dry_width_m"]*1000/d
                self.image(im,110-a/2,331,a,a*im.height/im.width)
            if "elevation" in layers:
                el = self.elevation(cfg,layers["elevation"],(220,317,370,97) if "dry_plan" in layers
                                    else (4,317,586,97),opts.get("elevation"))
        else:
            if context:
                self.context(cfg,layers["context"],(12,246,203,113) if wide else (252,53,157,81))
            a,b = ((13,373) if context else (312,219)) if wide else (307,145 if context else 57)
            self.box(a,b,101,24,.08)
            self.text(a+9,b+7.4,f"1:{den:g} at A2",4.4,True,g=1)
            bar = self.ruler(a+9,b+11.2,den,77,white=True)
            el = self.elevation(cfg,layers["elevation"],(0,513,420,81),opts.get("elevation"))
        self.c.showPage()
        self.c.save()
        return dict(page_mm=[self.w,self.h],plan_denominator=den,sections_denominator=sec,
                    elevation_denominator=el,origin_mm=[ox,oy],plan_bar=bar,sections=records)


def render(path,out,model=None):
    from .section_lines import prepare
    path = path.resolve()
    cfg,layers,cuts,hashes = load(path,model)
    artwork,strokes = prepare(cfg,cuts)
    sw = cfg["style"] in ("landscape", "soggy-wombats")
    stem = cfg.get("stem","Map")+"-A2-"
    files = {}
    for bw in ([False] if sw else [False,True]):
        filename = stem+("Whole.pdf" if sw else "BW-Large.pdf" if bw else "Sections.pdf")
        files[filename] = Page(out/filename,cfg,bw,sw).build(cfg,layers,cuts,artwork)
    if any(digest(path.parent/key)!=val for key,val in hashes.items()):
        raise ValueError("Changed map input")
    return dict(style=cfg["style"],north=cfg["north"],input_sha256=hashes,strokes=strokes,
                files=files,review="Check cut choices, labels, scale and site permissions before release")

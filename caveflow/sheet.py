"""A3 survey and true-colour review proofs in local coordinates."""
import math
import numpy as np
from PIL import Image, ImageDraw
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader
from reportlab.lib.units import mm
from . import profiles

DARK = "#10232D"
MINT = "#70DDC1"
INK = "#173341"


def nice(x):
    base = 10**math.floor(math.log10(x))
    return next(s*base for s in (1,1.25,1.5,2,2.5,3,4,5,6,8,10) if s*base >= x)


def project(uv, depth, colors, faces, w, h):
    bg = (0,0,0,0)
    img = Image.new("RGBA", (w,h), bg)
    draw = ImageDraw.Draw(img)
    if faces is not None:
        # Review proof only. Centroid ordering can misdraw intersecting triangles.
        paint = colors[faces].mean(axis=1).round().astype("u1").tolist()
        for k in np.argsort(depth[faces].mean(axis=1)):
            draw.polygon(uv[faces[k]].ravel().tolist(),fill=tuple(paint[k]))
    else:
        xy = uv.astype(int)
        order = np.argsort(depth)[::-1]
        _, top = np.unique((xy[:,1]*w+xy[:,0])[order],return_index=True)
        idx = order[top]
        pixels = np.zeros((h,w,4),np.uint8)
        for dx,dy in ((1,0),(-1,0),(0,1),(0,-1),(0,0)):
            x,y = xy[idx].T
            pixels[y+dy,x+dx,:3] = colors[idx]
            pixels[y+dy,x+dx,3] = 255
        img = Image.fromarray(pixels)
    return img


def entrance_label(fix):
    """Only an explicitly supplied principal entrance may be printed."""
    if (not isinstance(fix, dict) or fix.get("feature") != "entrance"
            or fix.get("datum") != "WGS84" or not isinstance(fix.get("source"), str)
            or not fix["source"].strip()):
        raise ValueError("Supply a sourced WGS84 fix for the physical cave entrance")
    lat, lon = fix.get("latitude"), fix.get("longitude")
    for value, limit in ((lat, 90), (lon, 180)):
        if type(value) not in (int, float) or not -limit <= value <= limit:
            raise ValueError("Invalid entrance coordinates")
    return f"Entrance approx.  {lat:.4f}°, {lon:.4f}°"


def sheet(path, title, xyz, rgb, indices, names, status, kind, north, entrance=""):
    title.encode("cp1252")
    c = Canvas(str(path),pagesize=(420*mm,297*mm), invariant=1)
    c.setTitle(title)
    c.setAuthor("OpenExploration")
    c.scale(mm,mm)

    def label(x,y,txt,size=10,col=INK,bold=False,width=390,right=False):
        font = "Helvetica-Bold" if bold else "Helvetica"
        size = min(size,width*mm/max(0.01,c.stringWidth(txt,font,1)))
        if size<7:
            raise ValueError("Shorten the map title or station name")
        c.setFont(font,size/mm)
        c.setFillColor(col)
        (c.drawRightString if right else c.drawString)(x,y,txt)

    def line(x,y,X,Y,col,width):
        c.setStrokeColor(col)
        c.setLineWidth(width)
        c.line(x,y,X,Y)

    c.setFillColor("#F4F3ED")
    c.rect(0,0,420,297,stroke=0,fill=1)
    label(13,280,title,25,bold=True,width=246)
    line2 = "    /    ".join(filter(None, (entrance, kind, status)))
    label(13,272,line2,10,width=247)
    label(407,281,"OPENEXPLORATION     /     FIELD REVIEW",11,bold=True,right=True)
    label(407,272,"For reference only - not for navigation",10,right=True)
    c.setFillColor(DARK)
    c.rect(12,95,396,170,fill=1,stroke=0)
    c.setFillColor("#FFFFFF")
    c.rect(12,14,396,76,fill=1,stroke=0)
    label(18,257,"01   /   PLAN",11,MINT,True)
    label(18,82,"02   /   ELEVATION     +X RIGHT     Z UP",11,INK,True)
    cuts = [] if names else profiles.suggest(xyz,indices)
    label(242 if cuts else 400,82,f"Vertical range   {np.ptp(xyz[:,2]):.2f} m",10,right=True)
    label(399,256,north,10,"#FFFFFF",True,right=True)
    line(403,254,403,261,MINT,.5)
    line(401.7,258.5,403,261,MINT,.5)
    line(404.3,258.5,403,261,MINT,.5)
    scales, skipped = [], []
    sections = []
    for panel,(ax,y,h,fg) in enumerate([(1,106,144,MINT),(2,24,52,INK)]):
        coords = xyz[:,[0,ax]]
        span = np.ptp(coords,axis=0)
        narrow=bool(panel and cuts)
        width = 218 if narrow else 372
        denom = nice(max(span[0]/(width-14),span[1]/h,0.001)*1000)
        scales.append(denom)
        centre = coords.min(0)+span/2
        uv = (coords-centre)*1000/denom+[24+width/2,y+h/2]
        if names:
            for a,b in indices:
                line(*uv[a],*uv[b],fg,0.7)
            occupied = []
            for (x,v),name in zip(uv,names):
                c.setFillColor("#FFB75A" if not panel else "#B25028")
                c.circle(x,v,0.85,stroke=0,fill=1)
                if panel:
                    continue
                width = c.stringWidth(name,"Helvetica",8)/mm
                if width > 70 or any(abs(v-b)<4 and x<r+1 and x+width>l-1
                                     for l,b,r in occupied) or x+width>402:
                    skipped.append(name)
                    continue
                name.encode("cp1252")
                label(x+1.2,v+1.3,name,8,"#FFFFFF")
                occupied.append((x,v,x+width))
        else:
            depth = xyz[:,2] if not panel else -xyz[:,1]
            px = (uv-[24,y-1])*[8,-8]+[0,(h+2)*8]
            img = project(px,depth,rgb,indices,width*8,(h+2)*8)
            c.drawImage(ImageReader(img),24,y-1,width,h+2,mask="auto")
            if cuts and not panel:
                sections=profiles.draw(c,cuts,centre,1000/denom,nice)
        bottom = y-6
        scale_m = denom*.045
        unit = 10**math.floor(math.log10(scale_m))
        length = max(u*unit for u in [1,2,5,10] if u*unit<=scale_m)
        end = 19+length*1000/denom
        line(19,bottom,end,bottom,fg,.6)
        for x in (19,end):
            line(x,bottom-1,x,bottom+1,fg,.5)
        label(end+3,bottom-.8,f"{length:g} m",9,fg)
        label(242 if narrow else 401,bottom-.8,f"1:{denom:g} at A3   /   print at 100%",9,fg,right=True)
    note = (f"Station network only. {len(skipped)} crowded labels omitted. See stations.csv."
            if names else "Review projection. Overlapping levels can obscure gaps and crossings.")
    label(13,7,note,9)
    label(407,7,"Metres    /    Local coordinates    /    No vertical exaggeration",9,right=True)
    c.showPage()
    c.save()
    return dict(scale_denominators=scales, omitted_plan_labels=skipped, cross_sections=sections)

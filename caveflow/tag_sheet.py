"""Generate physical-size vector label artwork, without raster resampling."""
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas

INK = "#112C32"
ACCENT = "#CE501F"
MUTE = "#476267"
RULE = "#93A7A8"


def runs(matrix, cell):
    """Unite consecutive dark cells on a row. Coordinates are mm from top left."""
    for y, row in enumerate(matrix):
        x = 0
        while x < 8:
            if row[x]:
                x += 1
                continue
            start = x
            while x < 8 and not row[x]:
                x += 1
            yield cell*(1+start), cell*(1+y), cell*(x-start), cell


def svg(name, matrix, cell, width, height):
    shapes = ''.join(f'M{x} {y}h{w}v{h}h-{w}z' for x,y,w,h in runs(matrix,cell))
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}mm" height="{height}mm" viewBox="0 0 {width} {height}">
<title>{name} / tag36h11 / {8*cell} mm outer black square</title>
<rect width="{width}" height="{height}" fill="#fff"/>
<path d="{shapes}" fill="#000"/>
<rect x="2" y="{height-5.4}" width="1.5" height="4" fill="{ACCENT}"/>
<g font-family="Helvetica,Arial,sans-serif" font-weight="bold" fill="#000">
<text x="5" y="{height-1.65}" font-size="4.6">{name}</text>
<text x="{width-2}" y="{height-2}" font-size="2.9" text-anchor="end">OpenExploration</text>
</g></svg>
"""


def make(out, codes, corner):
    cell, width, height = (8,80,90) if corner else (9,90,96)
    art = out/"labels"
    art.mkdir()
    c = Canvas(str(out/"OpenExploration-36h11-A4.pdf"), pagesize=A4, invariant=1)
    c.setTitle("OpenExploration | Survey targets OE-001 to OE-010")
    c.setAuthor("OpenExploration")
    def text(x,y,s,size=9,ink=INK,bold=False,right=False):
        c.setFont("Helvetica-Bold" if bold else "Helvetica",size)
        c.setFillColor(HexColor(ink))
        (c.drawRightString if right else c.drawString)(x*mm,(297-y)*mm,s)

    def line(x,y,u,v,ink=RULE,weight=.16):
        c.setStrokeColor(HexColor(ink))
        c.setLineWidth(weight*mm)
        c.line(x*mm,(297-y)*mm,u*mm,(297-v)*mm)

    def box(x,y,w,h,color):
        c.setFillColor(HexColor(color))
        c.rect(x*mm,(297-y-h)*mm,w*mm,h*mm,stroke=0,fill=1)

    def label(x,y,name,matrix):
        for u,sgn in ((x,-1),(x+width,1)):
            for v,d in ((y,-1),(y+height,1)):
                line(u+sgn*.4,v,u+sgn*2.5,v,MUTE)
                line(u,v+d*.4,u,v+d*2.5,MUTE)
        # A single fill avoids hairlines between adjacent cells.
        c.setFillColorRGB(0,0,0)
        path = c.beginPath()
        for u,v,w,h in runs(matrix,cell):
            path.rect((x+u)*mm,(297-y-v-h)*mm,w*mm,h*mm)
        c.drawPath(path,fill=1,stroke=0,fillMode=1)
        box(x+2,y+height-5.4,1.5,4,ACCENT)
        text(x+5,y+height-1.65,name,4.6*mm,"#000000",True)
        text(x+width-2,y+height-2,"OpenExploration",2.9*mm,"#000000",True,True)
        (art/(name+".svg")).write_text(svg(name,matrix,cell,width,height),encoding="utf8")

    for page in range(3):
        box(12,11,2,4,ACCENT)
        text(16,14.55,"OpenExploration",12,INK,True)
        text(198,14.3,f"FIELD SERIES     /     36h11      +      {page+1:02}   OF   {5 if corner else 4:02}",8,MUTE,True,True)
        start = 4*page
        text(12,25.2,f"Survey targets    OE-{start+1:03} to OE-{min(10,start+4):03}",20,INK,True)
        text(12,32.4,"A4   /   Print at actual size (100%).   Trim to the corner marks.   Keep the full white border.",10,MUTE)
        line(12,37,198,37)
        for j,(name,matrix) in enumerate(list(codes.items())[start:start+4]):
            label(12+(90-width)/2+96*(j%2),45+(96-height)/2+105*(j//2),name,matrix)
        if page == 2:
            text(12,156,"Mounted plate measurements",14,INK,True)
            text(12,162,"Measure the outside of the black square in both directions. Transfer the values to the registry.",9,MUTE)
            cols=[12,45,83,120,162]
            for x,s in zip(cols,["LABEL","WIDTH  /  mm","HEIGHT  /  mm","UNCERTAINTY  /  mm","DATE"]):
                text(x,171,s,8,MUTE,True)
            for i,name in enumerate(codes):
                y=174+i*7
                line(12,y,198,y)
                text(12,y+4.9,name,9,INK,True)
            line(12,244,198,244)
        line(12,254,198,254)
        text(12,261,"Scale check",10,INK,True)
        text(12,267,"Measure between the end ticks.",8.6,MUTE)
        text(12,272,"Check each printed sheet.",8.6,MUTE)
        for k in range(11):
            x=98+10*k
            line(x,267,x,267-(4 if k%5==0 else 2),INK,.22)
        line(98,267,198,267,INK,.22)
        text(98,272,"0",8,MUTE)
        text(198,272,"100 mm",8,MUTE,True,True)
        text(12,282,f"{width} × {height} mm label     /     100 × 100 mm plate     /     {8*cell} × {8*cell} mm black square     /     {cell} mm white margin",9,INK,True)
        c.showPage()
    if corner:
        box(12,11,2,4,ACCENT)
        text(16,14.55,"OpenExploration",12,INK,True)
        text(198,14.3,"PLATE TEMPLATE     /     FRONT FACE     /     1:1",8,MUTE,True,True)
        text(12,28,"Corner mount",22,INK,True)
        text(12,36,"A4   /   Actual size (100%).   Verify the outside square measures 100 mm in both directions.",10,MUTE)
        line(12,42,198,42)
        x,y=55,60
        box(x,y,100,100,"#FBE1CF")
        for a,b,u,v in [(0,0,100,0),(100,0,100,100),(0,100,100,100),(0,0,0,100)]:
            line(x+a,y+b,x+u,y+v,INK,.22)
        box(x+3,y+5,80,90,"#FFFFFF")
        box(x+11,y+13,64,64,"#E7EFF0")
        text(x+20,y+43,"64 mm black square",11,INK,True)
        text(x+20,y+50,"Placement guide only",10,MUTE)
        text(x+5,y+93,"OE-XXX",12,INK,True)
        text(x+80,y+93,"OpenExploration",8,INK,True,True)
        text(105,55,"100 mm",9,INK,True)
        text(13,67,"5 mm down",9,INK,True)
        text(13,72,"3 mm from left",9,INK,True)
        line(38,66,58,65)
        text(165,84,"80 × 90 mm",9,INK,True)
        text(165,89,"white label",9,MUTE)
        line(138,85,162,85)
        cx,cy=x+88,y+88
        c.setLineWidth(.22*mm)
        c.setStrokeColor(HexColor(INK))
        c.circle(cx*mm,(297-cy)*mm,3*mm,stroke=1,fill=0)
        line(cx-4,cy,cx+4,cy,INK)
        line(cx,cy-4,cx,cy+4,INK)
        line(cx+2.2,cy-2.2,163,132)
        text(164,128,"6 mm example",9,INK,True)
        text(164,133,"Check hardware",8.5,MUTE)
        text(164,138,"clearance first.",8.5,MUTE)
        line(cx,161,cx,168)
        line(155,161,155,168)
        line(cx,165,155,165,INK)
        text(149,173,"12 mm",8,INK,True,True)
        text(12,191,"01    Check the hardware",12,INK,True)
        text(12,198,"The centre mark is 12 mm from the right and bottom edges. The circle shows a 6 mm hole.",10,MUTE)
        text(12,204,"Test on scrap first. Check the acrylic supplier's edge limits and the full swing of the hardware.",10,MUTE)
        text(12,218,"02    Mount the printed label",12,INK,True)
        text(12,225,"Use opaque white matte stock. Align its top left as shown. Keep all metal clear of the white margin.",10,MUTE)
        text(12,231,"Measure the black square after mounting. Record width, height, uncertainty and date on page 3.",10,MUTE)
        text(12,245,"03    Record movement",12,INK,True)
        text(12,252,"Treat a hanging or sliding plate as an ID only. Check the same fixed rocks on each pass.",10,MUTE)
        text(12,258,"A visible target alone does not establish a survey station. Recover the plates after use.",10,MUTE)
        line(12,272,198,272)
        text(12,282,"100 × 100 × 3 mm acrylic     /     tag36h11     /     Corner mount",9,INK,True)
        c.showPage()
    box(12,11,2,4,ACCENT)
    text(16,14.55,"OpenExploration",12,INK,True)
    text(198,14.3,"FIELD COPY     /     TEMPORARY TARGETS",8,MUTE,True,True)
    text(12,28,"Placement and recovery",21,INK,True)
    text(12,36,"Use a new deployment ID for each trip or reset. Match each plate to nearby fixed rock on both passes.",9.5,MUTE)
    for x,y,u,title in [(12,49,105,"Site"),(112,49,198,"Date"),(12,61,105,"Deployment ID"),(112,61,198,"Recorder")]:
        text(x,y,title,9,INK,True)
        line(x+(27 if x==12 and y==61 else 18),y+1,u,y+1)
    box(12,70,186,10,INK)
    for x,s in [(14,"ID"),(36,"PLACED"),(60,"LANDMARK  /  PHOTO"),(132,"STABILITY"),(164,"RECOVERED")]:
        text(x,76.2,s,8,"#FFFFFF",True)
    for i,name in enumerate(codes):
        y=80+i*15
        if i%2==0:
            box(12,y,186,15,"#F1F6F6")
        text(14,y+8.5,name,9,INK,True)
        line(12,y+15,198,y+15)
    for x in (34,58,130,162):
        line(x,80,x,230)
    text(12,238,"Record times for placement and recovery. Use fixed, moved, unknown or unused for stability.",9,MUTE)
    text(12,244,"Only mark fixed after checking against the surrounding rock. Record unused plates too.",9,MUTE)
    text(12,256,"Final count",12,INK,True)
    for x,s in [(12,"Deployed"),(56,"Recovered"),(100,"Unused"),(144,"Outstanding IDs")]:
        text(x,265,s,9,INK,True)
        line(x,275,x+(54 if x==144 else 38),275)
    text(12,285,"Transfer to deployment.csv and run the recovery audit. Keep locations and evidence private.",9,MUTE)
    c.showPage()
    c.save()

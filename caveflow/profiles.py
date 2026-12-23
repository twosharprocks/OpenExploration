"""Metric cross sections for map insets. No envelope or interpolated closure."""
import numpy as np
from PIL import Image,ImageDraw
from reportlab.lib.utils import ImageReader


def cut(xyz,axis,at,limits,half=.06,faces=None):
    """XYZ metres. Looking +Y for a constant Y plane or +X for constant X.
    Return screen-right distance coordinate and height. Independent dots for
    clouds, separate straight intersections for mesh triangles.
    """
    lo,hi=limits
    if axis not in (0,1) or not lo<hi or not half>0 or not np.isfinite([lo,hi,at,half]).all():
        raise ValueError('Check cut axis, interval and thickness')
    across=1-axis
    sign=1 if axis==1 else -1
    if faces is None:
        keep=(abs(xyz[:,axis]-at)<=half)&(xyz[:,across]>=lo)&(xyz[:,across]<=hi)
        return xyz[keep][:,[across,2]]*[sign,1]
    rows=[]
    for i in range(0,len(faces),50000):
        q=xyz[faces[i:i+50000]]
        above=q[:,:,axis]>at
        q=q[above.any(1)&~above.all(1)]
        if not len(q):
            continue
        a=q.reshape(-1,3)
        b=q[:,[1,2,0]].reshape(-1,3)
        ids=(a[:,axis]>at)!=(b[:,axis]>at)
        a,b=a[ids],b[ids]
        p=a+(b-a)*((at-a[:,axis])/(b[:,axis]-a[:,axis]))[:,None]
        seg=p[:,[across,2]].reshape(-1,2,2)
        use=((seg[:,:,0]>=lo)&(seg[:,:,0]<=hi)).all(1)
        rows.append(seg[use]*[sign,1])
    return np.concatenate(rows) if rows else np.empty((0,2,2))


def suggest(xyz,faces):
    if len(xyz)<80 or np.ptp(xyz[:,2])<.05:
        return []
    axis=int(np.argmax(np.ptp(xyz[:,:2],axis=0)))
    lo,hi=np.min(xyz[:,axis]),np.max(xyz[:,axis])
    limits=[xyz[:,1-axis].min(),xyz[:,1-axis].max()]
    if hi-lo<.6 or limits[1]<=limits[0]:
        return []
    result=[]
    for f in (.25,.5,.75):
        at=float(lo+(hi-lo)*f)
        profile=cut(xyz,axis,at,limits,faces=faces)
        p=profile.reshape(-1,2)
        if len(p)<40 or np.ptp(p,axis=0).min()<.05:
            continue
        result.append((axis,at,profile))
    return result


def draw(c,items,center,scale,nice):
    """Apply to an A3 review sheet with canvas units in millimetres."""
    records=[]
    spans=[np.ptp(a.reshape(-1,2),axis=0) for _,_,a in items]
    denom=nice(max(max(w/42,h/39) for w,h in spans)*1000)
    c.saveState()
    c.setFillColor('#173341')
    c.setFont('Helvetica-Bold',3.55)
    direction='+Y' if items[0][0] else '+X'
    c.drawString(253,82,'03   /   SECTIONS     LOOKING '+direction)
    c.setFont('Helvetica',3.15)
    c.drawRightString(401,82,'1:'+f'{denom:g}')
    for i,(axis,at,profile) in enumerate(items):
        letter='ABC'[i]
        pts=profile.reshape(-1,2)
        ends=np.full((2,2),at,dtype=float)
        ends[:,1-axis]=[pts[:,0].min(),pts[:,0].max()] if axis else [-pts[:,0].min(),-pts[:,0].max()]
        uv=(ends-center)*scale+[210,178]
        c.saveState()
        c.setDash(2,1)
        for col,width in (('#10232D',.9),('#FFFFFF',.4)):
            c.setLineWidth(width)
            c.setStrokeColor(col)
            c.line(*uv.ravel())
        c.restoreState()
        for num,(x,y) in enumerate(uv):
            c.setFillColor('#FFFFFF')
            c.setStrokeColor('#173341')
            c.setLineWidth(.3)
            c.circle(x,y,2.2,stroke=1,fill=1)
            c.setFillColor('#173341')
            c.setFont('Helvetica-Bold',2.7)
            c.drawCentredString(x,y-.95,letter+"'"*num)
        mid=pts.min(0)+np.ptp(pts,axis=0)/2
        img=Image.new('L',(550,510),255)
        dr=ImageDraw.Draw(img)
        px=(profile-mid)*[12000/denom,-12000/denom]+[275,255]
        if profile.ndim==3:
            for seg in px:
                dr.line(tuple(seg.ravel()),fill=20,width=4)
        else:
            for x,y in px:
                dr.ellipse((x-2,y-2,x+2,y+2),fill=20)
        x=278+49*i
        c.drawImage(ImageReader(img),x-275/12,31,550/12,510/12)
        c.setFont('Helvetica-Bold',3.15)
        c.drawCentredString(x,26,letter+' - '+letter+"'")
        records.append(dict(id=letter,at_m=at,axis=axis,ends=ends.tolist(),denominator=denom,
                            samples=len(profile),width_m=.12 if profile.ndim==2 else 0.))
    c.restoreState()
    return records

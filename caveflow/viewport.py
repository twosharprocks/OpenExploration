"""Orthographic software preview. No display server, browser or GPU needed to render."""
from dataclasses import dataclass
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

BG=(12,30,42)
MINT=(93,234,202)
GOLD=(255,191,68)
RED=(255,94,99)


@dataclass(frozen=True)
class View:
    yaw: float = -16
    pitch: float = 19
    zoom: float = 1
    pan: tuple = (0,0)
    trim: int = 0
    cameras: bool = True
    gaps: bool = False
    alignment: bool = False
    points: bool = False
    selected: int = -1


def basis(v):
    a,b=np.deg2rad([v.yaw,v.pitch])
    c,s=np.cos(a),np.sin(a)
    d,h=np.cos(b),np.sin(b)
    matrix=np.array([[c,s,0],[s*h,-c*h,-d],[s*d,-c*d,h]])
    matrix[np.abs(matrix)<1e-14]=0
    return matrix


def transform(scene,v,size):
    bounds=[scene.xyz]
    if v.cameras and scene.cameras is not None:
        bounds.append(scene.cameras)
    low=np.min([x.min(0) for x in bounds],0).astype(float)
    high=np.max([x.max(0) for x in bounds],0).astype(float)
    centre=(low+high)*.5
    # Include all eight bounding-box corners when fitting an arbitrary view.
    matrix=basis(v)
    ext=np.abs(matrix)@(high-low)
    scale=.88*min(size[0]/max(ext[0],1e-7),size[1]/max(ext[1],1e-7))*v.zoom
    if not np.isfinite(scale) or scale<=0:
        raise ValueError("Choose a local coordinate frame")
    origin=np.r_[np.array(size)/2+v.pan,0.]
    def project(x):
        return np.einsum("ij,kj->ik",x-centre,matrix)*scale+origin
    return project,scale


def visible(p,size,clip):
    return ((p[:,0]>=0)&(p[:,0]<size[0])&(p[:,1]>=0)&(p[:,1]<size[1])&(p[:,2]<=clip))


def cloud(img,p,rgb,clip,radius=0):
    w,h=img.size
    keep=visible(p,img.size,clip)
    q=p[keep]
    ids=q[:,1].astype(int)*w+q[:,0].astype(int)
    buf=np.full(w*h,-np.inf)
    np.maximum.at(buf,ids,q[:,2])
    use=buf[ids]==q[:,2]
    out=np.asarray(img).copy().reshape(-1,3)
    out[ids[use]]=rgb[keep][use]
    result=Image.fromarray(out.reshape(h,w,3))
    if radius:
        # Expand only onto blank pixels, preserving colours of measured samples.
        mask=Image.fromarray(np.isfinite(buf).reshape(h,w).astype("u1")*255)
        wide=result.copy()
        for dx,dy in ((0,1),(0,-1),(1,0),(-1,0)):
            wide.paste(result,(dx,dy),mask)
        wide.paste(result,mask=mask)
        return wide
    return result


def boundaries(faces):
    # Edges used once include both outer limits and internal openings.
    edges=np.concatenate([faces[:,[0,1]],faces[:,[1,2]],faces[:,[2,0]]]).astype("i8")
    edges.sort(axis=1)
    keys,counts=np.unique((edges[:,0]<<32)+edges[:,1],return_counts=True)
    keys=keys[counts==1]
    return np.column_stack((keys>>32,keys & 0xffffffff))


def mesh(img,p,rgb,faces,clip,gaps):
    w,h=img.size
    q=p[faces]
    use=((q[:,:,2].max(1)<=clip)&(q[:,:,0].max(1)>=0)&(q[:,:,1].max(1)>=0)
         &(q[:,:,0].min(1)<w)&(q[:,:,1].min(1)<h))
    q=q[use]
    tri=faces[use]
    if not len(q):
        return
    # Painter order gives an inexpensive two-sided preview. This is not a depth measurement.
    order=np.argsort(q[:,:,2].mean(1))
    normal=np.cross(q[:,1]-q[:,0],q[:,2]-q[:,0])
    normal/=np.maximum(np.linalg.norm(normal,axis=1,keepdims=True),1e-15)
    light=.57+.5*np.abs(normal@np.array([-.28,.48,.83]))
    colours=(rgb[tri].mean(1)*light[:,None]).clip(0,255).astype("u1")
    coords=np.rint(q[:,:,:2]).astype("i4").reshape(-1,6)
    draw=ImageDraw.Draw(img)
    for group in range(0,len(order),16000):
        ii=order[group:group+16000]
        for pixels,colour in zip(coords[ii].tolist(),colours[ii].tolist()):
            draw.polygon(pixels,fill=tuple(colour))
    if gaps:
        for edge in p[boundaries(faces),:2].reshape(-1,4):
            draw.line(edge.tolist(),fill=GOLD,width=2)


def support(img,p,clip):
    """Flag cells surrounded by observations in this projection only."""
    size=img.size
    step=6
    occ=np.zeros(((size[1]+step-1)//step,(size[0]+step-1)//step),"u1")
    xy=(p[visible(p,size,clip),:2]/step).astype(int)
    occ[xy[:,1],xy[:,0]]=255
    mask=Image.fromarray(occ)
    # A broad closing finds breaks. Opposing observations identify larger voids.
    closed=np.array(mask.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.MinFilter(9)))
    across=np.maximum.accumulate(occ,1)&np.maximum.accumulate(occ[:,::-1],1)[:,::-1]
    down=np.maximum.accumulate(occ,0)&np.maximum.accumulate(occ[::-1],0)[::-1]
    gaps=((closed & (across|down)) | (across&down)) & ~occ
    img.paste(GOLD,(0,0,*size),Image.fromarray(gaps//3).resize(size,Image.Resampling.NEAREST))


def error_colours(values):
    high=max(float(np.percentile(values,95)),1e-9)
    f=np.clip(values/high,0,1)[:,None]
    return np.where(f<.5,np.array(MINT)+2*f*(np.subtract(GOLD,MINT)),
                    np.array(GOLD)+(2*f-1)*np.subtract(RED,GOLD)).astype("u1")


def render(scene,v,size,quick=False):
    project,scale=transform(scene,v,size)
    skip=max(1,len(scene.xyz)//45000) if quick else 1
    p=project(scene.xyz[::skip])
    clip=p[:,2].max()-np.ptp(p[:,2])*v.trim/100 if v.trim else np.inf
    img=Image.new("RGB",size,BG)
    rgb=scene.rgb[::skip] if scene.rgb is not None else np.tile(np.array([130,195,204],"u1"),(len(p),1))
    if v.alignment:
        rgb=(rgb*.52).astype("u1")
    solid=(scene.faces is not None and not v.points and not quick and len(scene.faces)<=500000)
    if solid:
        mesh(img,p,rgb,scene.faces,clip,v.gaps)
    else:
        img=cloud(img,p,rgb,clip,int(len(p)<300000 and not quick))
    if v.gaps and not quick and scene.lines is None and (not solid or scene.observations is not None):
        support(img,p if scene.observations is None else project(scene.observations),clip)
    draw=ImageDraw.Draw(img)
    if scene.lines is not None and skip==1:
        for a,b in scene.lines:
            if max(p[a,2],p[b,2])<=clip:
                draw.line([*p[a,:2],*p[b,:2]],fill=MINT,width=3)
        for x,y,_ in p[visible(p,size,clip)]:
            draw.ellipse((x-4,y-4,x+4,y+4),fill=BG,outline=MINT,width=2)
    if v.alignment and scene.errors is not None:
        q=project(scene.checks)
        colours=error_colours(scene.errors)
        take=np.flatnonzero(visible(q,size,clip))
        take=take[np.argsort(scene.errors[take])]
        for j in take[::max(1,len(take)//18000)]:
            x,y=q[j,:2]
            r=2 if len(take)>100 else 5
            draw.ellipse((x-r,y-r,x+r,y+r),fill=tuple(map(int,colours[j])))
        i=int(scene.errors.argmax())
        if q[i,2]<=clip:
            x,y=q[i,:2]
            draw.ellipse((x-9,y-9,x+9,y+9),outline="white",width=2)
    xy=None
    if v.cameras and scene.cameras is not None:
        q=project(scene.cameras)
        xy=q[:,:2]
        if scene.look is None and len(q)>1:
            draw.line(xy.ravel().tolist(),fill=MINT,width=2)
        else:
            directions=scene.look@basis(v)[:2].T if scene.look is not None else np.zeros_like(xy)
            for (x,y),(dx,dy) in zip(xy,directions):
                draw.line((x,y,x+dx*23,y+dy*23),fill=MINT,width=2)
        for i,(x,y) in enumerate(xy):
            if i==v.selected:
                continue
            r=4 if scene.look is not None else 1
            draw.ellipse((x-r,y-r,x+r,y+r),fill=MINT,outline=BG if r>1 else MINT)
        if 0<=v.selected<len(q):
            x,y=xy[v.selected]
            draw.ellipse((x-7,y-7,x+7,y+7),fill=GOLD,outline="white",width=2)
    return img,xy,scale

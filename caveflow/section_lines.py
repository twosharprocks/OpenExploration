"""Trace supported section strokes for print, leaving measurement gaps open."""
import numpy as np
from PIL import Image, ImageDraw


def _thin(mask):
    # Zhang-Suen thinning. Padding on all sides is empty.
    m = mask.copy()
    mid = m[1:-1,1:-1]
    ring = (m[:-2,1:-1],m[:-2,2:],m[1:-1,2:],m[2:,2:],
            m[2:,1:-1],m[2:,:-2],m[1:-1,:-2],m[:-2,:-2])
    n,e,s,w = ring[::2]
    while True:
        changed = False
        for phase in (0,1):
            count = sum(ring)
            enters = sum(~a & b for a,b in zip(ring,ring[1:]+ring[:1]))
            keep = ((n & e & w) | (n & s & w) if phase else
                    (n & e & s) | (e & s & w))
            trim = mid & (count>=2) & (count<=6) & (enters==1) & ~keep
            if trim.any():
                mid[trim] = False
                changed = True
        if not changed:
            return m


def _paths(pixels):
    # Ignore diagonals already linked by a horizontal and vertical edge.
    nodes = set(zip(*np.nonzero(pixels.T)))
    graph = {}
    for x,y in nodes:
        graph[x,y] = {(x+i,y+j) for i in (-1,0,1) for j in (-1,0,1)
                      if (i or j) and (x+i,y+j) in nodes and
                      not (i and j and ((x+i,y) in nodes or (x,y+j) in nodes))}
    # Small side spurs are often returns scattered across the slice thickness.
    for start in sorted(nodes):
        if len(graph[start])!=1:
            continue
        path = [start]
        while len(path)<15:
            nxt = graph[path[-1]].difference(path[-2:])
            if len(nxt)!=1:
                break
            path.append(next(iter(nxt)))
        if len(path)<15 and (len(graph[path[-1]])>2 or len(path)<10):
            for a,b in zip(path,path[1:]):
                graph[a].remove(b)
                graph[b].remove(a)
    ends = {p for p in nodes if len(graph[p])!=2}
    for start in sorted(ends)+sorted(nodes-ends):
        while graph[start]:
            path = [start]
            while graph[path[-1]]:
                a = path[-1]
                b = min(graph[a])
                graph[a].remove(b)
                graph[b].remove(a)
                path.append(b)
                if b in ends:
                    break
            yield np.asarray(path,dtype=float)


def _smooth(p):
    if len(p)<5:
        return p
    loop = np.array_equal(p[0],p[-1])
    q = p[:-1] if loop else p
    for _ in range(3):
        pad = np.pad(q,((3,3),(0,0)),mode="wrap" if loop else "edge")
        q = sum(pad[k:k+len(q)] for k in range(7))/7
        if not loop:
            q[0],q[-1] = p[0],p[-1]
    return np.vstack((q,q[0])) if loop else q


def trace(points, radius=.075):
    """Return open paths in section metres. Never close or fill the entire slice."""
    if not 0 < radius <= .25:
        raise ValueError("Section support radius should be in (0, 0.25] metres")
    step = radius/6
    origin = points.min(0)-9*step
    q = np.rint((points-origin)/step)
    w,h = (int(n)+10 for n in q.max(0))
    if w*h>8000000:
        raise ValueError("Narrow the section limits or use sample rendering")
    mask = Image.new("1",(w,h))
    pen = ImageDraw.Draw(mask)
    for x,y in q:
        pen.ellipse((x-6,y-6,x+6,y+6),fill=1)
    raster = np.asarray(mask,dtype=bool)
    lines = []
    for p in _paths(_thin(raster)):
        a = _smooth(p)
        # No smoothing across the interior of a corner or an unobserved void.
        ix,iy = np.rint(a).astype(int).T
        good = raster[iy,ix]
        a[~good] = p[~good]
        lines.append(a*step+origin)
    return lines


def prepare(cfg, cuts):
    """Compute each set of strokes once, in metres, for every edition."""
    artwork, report = [], []
    radius = cfg.get("section_radius_m",0 if cfg.get("style") in ("cegsa-printable", "portrait") else .075)
    for i,(_,_,data,_) in enumerate(cuts):
        spec = cfg["sections"][i] if cfg.get("sections") else {}
        if data.ndim==3:
            method, lines = "mesh", None
        elif "lines_m" in spec:
            method = "reviewed"
            lines = [np.asarray(a,dtype=float) for a in spec["lines_m"]]
            if not lines:
                raise ValueError("Reviewed section needs at least one stroke")
            for a in lines:
                if (a.ndim!=2 or a.shape[1]!=2 or len(a)<2 or not np.isfinite(a).all()
                        or (a<data.min(0)-.02).any() or (a>data.max(0)+.02).any()):
                    raise ValueError("Reviewed section stroke outside measured extent")
        else:
            lines = trace(data,radius) if radius else []
            method = "traced" if lines else "samples"
        artwork.append(lines)
        report.append(dict(key="ABCD"[i],method=method,paths=len(lines or []),
                           radius_m=radius if method=="traced" else None))
    return artwork,report

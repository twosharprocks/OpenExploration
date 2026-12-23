"""Order alternative views of a manually selected feature. No edits or triangulation."""
from dataclasses import dataclass

import numpy as np

from . import photo_track
from .photopoint import MIN_ANGLE

BATCH = 12


@dataclass(frozen=True)
class Evidence:
    name: str
    match: photo_track.Candidate
    detail: float
    margin: float


@dataclass(frozen=True)
class Choice:
    name: str
    angle: float
    detail: float
    score: float
    correlation: float


def direction(frame, pixel):
    return frame.rotation.T @ frame.lens.ray(pixel)


def search_order(frames, source, pixel, points):
    """Use nearby cloud samples solely to order reads, never to choose a pixel."""
    camera = frames[source]
    ray = direction(camera, pixel)
    points = np.asarray(points)
    vectors = points[::max(1, len(points)//20000)] - camera.centre
    depths = vectors @ ray
    valid = depths > 0
    possible = depths[valid]
    if len(possible):
        distances = np.linalg.norm(vectors[valid]/possible[:, None]-ray, axis=1)
        near = possible[np.argsort(distances)[:15]]
        d = np.median(near)
        probes = camera.centre + (d*np.array([.65, 1., 1.55]))[:, None]*ray
    else:
        probes = []
    priorities = []
    directions = {}
    for name, frame in frames.items():
        if name == source:
            continue
        quality = 0.
        for probe in probes:
            v = probe-frame.centre
            if (frame.rotation @ v)[2] <= 1e-6*np.linalg.norm(v):
                continue
            f = frame.project(probe)/frame.lens.size
            margin = min(f.min(), (1-f).min())
            if margin <= 0:
                continue
            cosine = np.clip(ray @ v / np.linalg.norm(v), -1., 1.)
            angle = np.degrees(np.arccos(cosine))
            value = min(1.,margin/.15)*min(1.,angle/18.)*min(1.,38./max(angle,1.))
            if value>quality:
                quality = value
                directions[name] = v/np.linalg.norm(v)
        priorities.append((-quality, name))
    # Spread the first reads across viewpoints rather than a burst at one position.
    early, later = [], []
    for _,name in sorted(priorities):
        if name in directions and all(directions[name] @ directions[k]<.9994 for k in early):
            early.append(name)
        else:
            later.append(name)
    return early+later


def patch_quality(image, xy):
    """Local contrast, fine detail and fraction clear of exposure clipping."""
    x, y = np.floor(xy).astype(int)
    w, h = image.size
    r = max(14, int(max(w,h)/110))
    patch = image.crop((max(0,x-r), max(0,y-r), min(w,x+r), min(h,y+r)))
    z = np.asarray(patch.convert("L"), dtype=float)
    contrast = z.std()
    gradient = sum(np.abs(np.diff(z, axis=i)).mean() for i in range(2))/2
    usable = ((z>5)&(z<250)).mean()
    return float(usable * min(1., contrast/25.) * min(1., gradient/9.))


def inspect(frames, source, pixel, image, name, target):
    a, b = frames[source], frames[name]
    match = photo_track.suggest(a, b, image, target, pixel)
    p, q = direction(a,pixel), direction(b,match.xy)
    # For a pair of skew rays, require both closest points to be in front.
    cos = float(p @ q)
    shift = b.centre-a.centre
    if abs(cos)>.999999 or (p-cos*q) @ shift <= 0 or (cos*p-q) @ shift <= 0:
        raise ValueError("No forward intersection")
    f = np.asarray(match.xy)/b.lens.size
    margin = float(np.clip(min(f.min(), (1-f).min())/.12, 0., 1.))
    return Evidence(name, match, patch_quality(target,match.xy), margin)


def rank(frames, marks, candidates, dismissed=()):
    """Reward a useful new angle and reliable image evidence, independent of a fitted XYZ."""
    if not marks:
        return []
    rays = np.array([direction(frames[n], uv) for n,uv in marks.items()])
    centres = np.array([frames[n].centre for n in marks])
    result = []
    available = []
    for e in candidates:
        if e.name in marks or e.name in dismissed:
            continue
        frame = frames[e.name]
        if np.linalg.norm(centres-frame.centre,axis=1).min()<=1e-12:
            continue
        ray = direction(frame,e.match.xy)
        angles = np.degrees(np.arccos(np.clip(np.abs(rays @ ray),0,1)))
        nearest = float(angles.min())
        # Views nearly parallel to every observation have little depth leverage.
        if nearest < .5:
            continue
        diversity = .7*min(nearest/16.,1.) + .3*min(float(angles.max())/25.,1.)
        texture = np.clip((e.match.correlation-.76)/.24,0.,1.)
        repeat = max(0.,1.-e.match.roundtrip/1.5)
        score = .44*diversity + .23*texture + .13*repeat + .14*e.detail + .06*e.margin
        result.append(Choice(e.name,nearest,e.detail,float(score),e.match.correlation))
        available.append(ray)
    if not available:
        return []
    # Prefer a view that clears the existing depth gate. If two further views
    # are needed, favour an endpoint of a viable pair. Never count it as marked.
    cutoff = np.cos(np.radians(MIN_ANGLE))
    priority = {}
    if np.min(np.abs(rays @ rays.T)) > cutoff:
        options = np.asarray(available)
        now = np.min(np.abs(options @ rays.T),axis=1) <= cutoff
        later = np.min(np.abs(options @ options.T),axis=1) <= cutoff
        for i,row in enumerate(result):
            priority[row.name] = 2 if now[i] else 1 if later[i] else 0
    return sorted(result,key=lambda row:(-priority.get(row.name,0),-row.score,row.name))


def scan(group, source, pixel, image, points, exclude, stop, events):
    """Read at most one batch, one original at a time. No GUI objects in this worker."""
    try:
        if image is None:
            image = group.original(source)
        margin = 16*max(1.,max(image.size)/1800)
        if np.min(np.minimum(pixel,np.array(image.size)-pixel)) < margin+.5:
            events.put(("edge",source,None))
            return
        order = search_order(group.frames,source,pixel,points)
        todo = [n for n in order if n not in exclude][:BATCH]
        for n in todo:
            if stop.is_set():
                return
            try:
                target = group.original(n)
            except Exception as error:
                events.put(("unavailable",n,str(error)))
                continue
            try:
                if stop.is_set():
                    return
                evidence = inspect(group.frames,source,pixel,image,n,target)
            except (ValueError,np.linalg.LinAlgError):
                evidence = None
            finally:
                target.close()
            events.put(("checked",n,evidence))
    except Exception as error:
        events.put(("error",source,str(error)))
    finally:
        events.put(("done",source,None))

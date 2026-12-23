"""Build a photo-disjoint check set from one fixed COLMAP registration."""
import argparse
import json
from pathlib import Path

import numpy as np

from .selection import views
from .__main__ import sha


def camera(pose):
    """COLMAP world to camera rotation and camera centre in native coordinates."""
    q = np.asarray(pose, dtype=float)
    if q.shape != (7,) or not np.isfinite(q).all() or not np.isclose(q[:4] @ q[:4], 1):
        raise ValueError("Invalid camera pose")
    w, x, y, z = q[:4]
    rotation = np.array([
        [1-2*(y*y+z*z), 2*(x*y-w*z), 2*(x*z+w*y)],
        [2*(x*y+w*z), 1-2*(x*x+z*z), 2*(y*z-w*x)],
        [2*(x*z-w*y), 2*(y*z+w*x), 1-2*(x*x+y*y)]])
    return rotation, -rotation.T @ q[4:]


def select(data, focus, excluded, count, minimum, maximum=None, shared=8, degree=3):
    """Choose by overlap with the focus. Drop weakly supported views before accepting."""
    focus, excluded = set(focus), set(excluded)
    if not focus or not focus <= excluded or not excluded <= data.keys():
        raise ValueError("All focus views must be excluded and all names registered")
    if (not 5 <= count <= 100 or not 1 <= degree < count or shared < 1
            or not np.isfinite(minimum) or minimum < 0
            or maximum is not None and (not np.isfinite(maximum) or maximum <= minimum)):
        raise ValueError("Invalid view count, support or distance")
    centres = np.stack([camera(data[n][0])[1] for n in sorted(focus)])
    tracks = set().union(*(data[n][1] for n in focus))
    scores = {}
    for n in data.keys() - excluded:
        overlap = len(data[n][1] & tracks)
        if overlap < shared:
            continue
        d = float(np.linalg.norm(centres - camera(data[n][0])[1], axis=1).min())
        if d >= minimum and (maximum is None or d < maximum):
            scores[n] = dict(tracks=overlap, distance=d)
    ranking = sorted(scores, key=lambda n: (-scores[n]['tracks'], n))
    # A high overlap with the focus can hide a solitary view. Grow the ranked
    # pool until its mutually supported core contains enough photos.
    graph = {}
    for name in ranking:
        links = {n for n in graph if len(data[n][1] & data[name][1]) >= shared}
        graph[name] = links
        for n in links:
            graph[n].add(name)
        if len(graph) < count or len(links) < degree:
            continue
        group = set(graph)
        while len(group) >= count:
            weak = {n for n in group if len(graph[n] & group) < degree}
            if not weak:
                break
            group -= weak
        while len(group) > count:
            # Never discard a neighbour needed by a view at minimum degree.
            needed = set().union(*(graph[n] for n in group if len(graph[n] & group) == degree))
            drop = next((n for n in reversed(graph) if n in group - needed), None)
            if drop is None:
                break
            group.remove(drop)
        if len(group) == count:
            return {n: dict(**scores[n], neighbours=len(group & graph[n])) for n in sorted(group)}
    raise ValueError("No supported selection found. Review the distance range and track counts.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("focus", type=Path, help="Subset of the original views facing the test region")
    parser.add_argument("exclude", type=Path, help="Every image used by the original dense run")
    parser.add_argument("output", type=Path, help="New local directory")
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--minimum", type=float, default=0, help="Minimum centre offset in sparse model units")
    parser.add_argument("--maximum", type=float, help="Exclusive maximum in sparse model units")
    from .storage import parse_paths
    a = parse_paths(parser, writes="output")
    try:
        def names(path):
            return path.read_text(encoding="utf-8-sig").splitlines()
        if a.output.resolve().is_relative_to(a.model.resolve()):
            raise ValueError("Keep results outside the model")
        result = select(views(a.model), names(a.focus), names(a.exclude), a.count, a.minimum, a.maximum)
        info = dict(model=sha(a.model/"images.bin"), focus=sha(a.focus), excluded=sha(a.exclude),
                    minimum=a.minimum, maximum=a.maximum, views=result)
        a.output.mkdir(parents=True, exist_ok=False)
        (a.output/"selection.lst").write_text("\n".join(result)+"\n", encoding="utf8")
        (a.output/"selection.json").write_text(json.dumps(info, indent=2), encoding="utf8")
        print(f"Selected {len(result)} withheld photos")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

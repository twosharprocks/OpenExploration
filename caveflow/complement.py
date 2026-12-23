"""Extend an existing dense selection using sparse tracks and angular diversity."""
import argparse
from pathlib import Path
import numpy as np
from .__main__ import sha, write


def extend(centres, tracks, points, seeds, count, *, minimum=8, angle=8.):
    """Greedy selection restricted to tracks inside the region of interest.

    Each new view must overlap at least two selected views. Prefer a third
    observation and a useful angular baseline over repeated coverage.
    """
    seeds = list(seeds)
    if (len(set(seeds)) != len(seeds) or len(seeds) < 2 or
            not set(seeds) <= tracks.keys() or not 1 <= count <= 100 or
            minimum < 1 or not 0 < angle < 90 or not points):
        raise ValueError("Check region, seeds, count, angle and overlap")
    active = {k: set(v).intersection(points) for k, v in tracks.items()}
    rays = {}
    for k, ids in active.items():
        if not ids:
            continue
        order = sorted(ids)
        vec = np.stack([points[i] for i in order]) - np.asarray(centres[k], float)
        lengths = np.linalg.norm(vec, axis=1)
        if vec.shape != (len(order), 3) or not np.isfinite(vec).all() or np.any(lengths <= 0):
            raise ValueError("Invalid camera or track coordinates")
        rays[k] = dict(zip(order, vec / lengths[:, None]))
    chosen, log = [], []
    seen = {i: [] for i in points}
    diverse = set()
    threshold = np.cos(np.deg2rad(angle))

    def useful(i, v):
        return i not in diverse and any(0 <= u @ v <= threshold for u in seen[i])

    def include(name):
        chosen.append(name)
        for i in active[name]:
            v = rays[name][i]
            if useful(i, v):
                diverse.add(i)
            seen[i].append(v)

    for k in seeds:
        include(k)
    for _ in range(count):
        best = None
        for k in sorted(active.keys() - set(chosen)):
            ids = active[k]
            if len(ids) < minimum or sum(len(ids & active[j]) >= minimum for j in chosen) < 2:
                continue
            first = sum(not seen[i] for i in ids)
            second = sum(len(seen[i]) == 1 for i in ids)
            third = sum(len(seen[i]) == 2 for i in ids)
            spread = sum(useful(i, rays[k][i]) for i in ids)
            score = first + 3*second + 5*third + 4*spread
            if score and (best is None or score > best[0]):
                best = score, k, dict(name=k, score=score, new=first, second=second,
                                      third=third, new_angles=spread)
        if best is None:
            break
        include(best[1])
        log.append(best[2])
    return chosen, log


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for k in ('model', 'seeds', 'output'):
        p.add_argument(k, type=Path)
    p.add_argument('--exclude', type=Path)
    p.add_argument('--centre', nargs=3, type=float, required=True)
    p.add_argument('--radius', type=float, required=True)
    p.add_argument('--add', type=int, required=True)
    p.add_argument('--shared', type=int, default=8)
    p.add_argument('--angle', type=float, default=8.)
    from .storage import parse_paths
    a = parse_paths(p, writes="output")
    try:
        import pycolmap as pc
        out = a.output.resolve()
        if out.exists() or out.is_relative_to(a.model.resolve()):
            raise ValueError("Use a fresh directory outside the model")
        if not np.isfinite([*a.centre, a.radius]).all() or a.radius <= 0:
            raise ValueError("Expected a finite sphere in model coordinates")
        seeds = a.seeds.read_text(encoding='utf-8-sig').splitlines()
        exclude = set(a.exclude.read_text(encoding='utf-8-sig').splitlines()) if a.exclude else set()
        if len(seeds) + a.add > 100:
            raise ValueError("Dense trial limit is 100 images")
        hashes = {v.name: sha(v) for v in a.model.glob('*.bin')}
        if not {'images.bin', 'cameras.bin', 'points3D.bin'} <= hashes.keys():
            raise ValueError("Expected a binary COLMAP model")
        rec = pc.Reconstruction(a.model)
        xyz = {k: v.xyz.copy() for k, v in rec.points3D.items()
               if np.linalg.norm(v.xyz - a.centre) <= a.radius and v.track.length() >= 3}
        centres, tracks = {}, {}
        for i in rec.reg_image_ids():
            im = rec.images[i]
            if im.name in exclude:
                continue
            centres[im.name] = im.projection_center()
            tracks[im.name] = set()
        for pid in xyz:
            for e in rec.points3D[pid].track.elements:
                name = rec.images[e.image_id].name
                if name in tracks:
                    tracks[name].add(pid)
        names, log = extend(centres, tracks, xyz, seeds, a.add, minimum=a.shared, angle=a.angle)
        if hashes != {v.name: sha(v) for v in a.model.glob('*.bin')}:
            raise ValueError("Source changed")
        out.mkdir(parents=True)
        result = out/'views.lst'
        result.write_text('\n'.join(names)+'\n', encoding='utf-8')
        write(out/'selection.json', dict(model=hashes, seeds=sha(a.seeds), code=sha(Path(__file__)),
              exclude=sha(a.exclude) if a.exclude else None, centre=a.centre, radius=a.radius,
              shared=a.shared, angle=a.angle, requested=a.add, added=log, tracks=len(xyz),
              views=sha(result), pycolmap=pc.__version__))
        print(f"{len(log)} of {a.add} requested views added, {len(names)} total")
    except (ValueError, RuntimeError, ImportError, OSError) as e:
        p.error(str(e))


if __name__ == '__main__':
    main()

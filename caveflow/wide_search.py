"""Seek extra photographs of depth warnings without consulting existing 3D track IDs."""
import argparse
import csv
from functools import lru_cache
from pathlib import Path
import shutil
import numpy as np

from .photo_audit import inputs
from .recovery_mesh import read, sha, write
from .refine_evidence import require


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def project(x, centre, matrix):
    p = (x-centre) @ matrix.T
    return p[..., :2] / np.maximum(p[..., 2:], 1e-10)


def warp(x, centre, matrix, other, dest):
    """Transfer local offsets on the plane through x facing the two cameras."""
    a = x-centre
    normal = unit(unit(a)+unit(x-other))
    inv = np.linalg.inv(matrix)
    delta = inv[:, :2] - np.outer(a, normal @ inv[:, :2]) / (normal @ a)
    q = dest @ (x-other)
    jac = (dest[:2] - np.outer(q[:2]/q[2], dest[2])) @ delta
    return jac * ((matrix @ a)[2] / q[2])


def peak(scores, exclusion=5):
    """Subpixel maximum and separation from the strongest distinct peak."""
    y, x = np.unravel_index(scores.argmax(), scores.shape)
    if not (0 < x < scores.shape[1]-1 and 0 < y < scores.shape[0]-1):
        return None
    v = float(scores[y, x])
    def adjust(left, right):
        return .5*(right-left)/max(2*v-left-right, 1e-8)
    offset = np.array([x+adjust(scores[y,x-1], scores[y,x+1]),
                       y+adjust(scores[y-1,x], scores[y+1,x])])
    other = scores.copy()
    other[max(0,y-exclusion):y+exclusion+1, max(0,x-exclusion):x+exclusion+1] = -1
    return offset, v, v-float(other.max())


@lru_cache(maxsize=96)
def grid(radius):
    return np.mgrid[-radius:radius+1, -radius:radius+1][::-1].transpose(1,2,0).astype(np.float32)


def locate(cv, source, target, uv, predicted, jac, radius):
    """Unconstrained 2D search, with a reverse check at the detected position."""
    half = 12
    c = uv-.5
    if np.any(c < half+7) or np.any(c >= np.array(source.shape[::-1])-half-7):
        return None
    sv = np.linalg.svd(jac, compute_uv=False)
    if sv[-1] < .32 or sv[0] > 3.5 or sv[0]/sv[-1] > 2.5:
        return None
    box = grid(radius+half) @ jac.astype(np.float32).T + (predicted-.5).astype(np.float32)
    ok = (box >= 1).all(2) & (box < np.array(target.shape[::-1])-2).all(2)
    valid = cv.erode(ok.astype(np.uint8), np.ones((2*half+1,)*2,np.uint8))[half:-half,half:-half]
    if not valid.any():
        return None
    dest = cv.remap(target, box, None, cv.INTER_LINEAR)
    size = 2*half+1
    src = cv.getRectSubPix(source, (size+14,)*2, tuple(c.astype(float)))
    tile = src[7:-7,7:-7]
    if tile.std() < 2.5:
        return None
    scores = cv.matchTemplate(dest, tile, cv.TM_CCOEFF_NORMED)
    scores[valid == 0] = -1
    best = peak(scores)
    if best is None:
        return None
    offset, score, gap = best
    if score < .70 or gap < .06:
        return None
    patch = cv.getRectSubPix(dest, (size,size), tuple((offset+half).astype(float)))
    back = peak(cv.matchTemplate(src, patch, cv.TM_CCOEFF_NORMED))
    if back is None or np.linalg.norm(back[0]-7) > 1.5:
        return None
    return predicted + jac @ (offset-radius), score, gap


def consensus(votes):
    """At least two original photos, with support in both image sets."""
    if len(votes) < 2:
        return None
    xy = np.array([v['uv'] for v in votes])
    centre = np.median(xy, axis=0)
    keep = np.linalg.norm(xy-centre, axis=1) <= 1.6
    subset = [v for v, yes in zip(votes, keep) if yes]
    if len(subset)*2 <= len(votes) or {v['side'] for v in subset} != {'A','B'}:
        return None
    return dict(uv=np.median(xy[keep], axis=0).tolist(), votes=len(subset),
                correlation=float(np.median([v['score'] for v in subset])))


def candidates(point, origin, C, P, dims, fresh):
    delta = point-C
    uvw = np.einsum('ijk,ik->ij', P, delta)
    uv = uvw[:, :2]/np.maximum(uvw[:, 2:], 1e-10)
    angle = np.rad2deg(np.arccos(np.clip(unit(delta) @ unit(point-origin), -1, 1)))
    valid = (fresh & (angle >= 8) & (angle <= 50) & (uvw[:, 2] > 0)
             & (np.linalg.norm(delta, axis=1) <= 8)
             & np.all((uv >= 18) & (uv < dims-18), axis=1))
    return [(int(i), float(angle[i]), uv[i]) for i in np.flatnonzero(valid)]


def run(trial, split, matches, probe, check, review, out):
    import cv2 as cv
    import pycolmap
    require(not out.exists() and all(not out.resolve().is_relative_to(p.resolve()) for p in
            (trial, split, matches, probe, check, review)) and
            shutil.disk_usage(next(p for p in out.resolve().parents if p.exists())).free/2**30 > 52,
            'Choose new local output and preserve disk reserve')
    sel = inputs(trial, split)
    meta = read(matches/'match.json')
    q, h, rev = [read(p/'receipt.json') for p in (probe, check, review)]
    require(meta['selection'] == sha(split/'selection.json') and sha(matches/'rays.npz') == meta['rays']
            and sha(matches/'match.json') == q['matches'] and sha(probe/'receipt.json') == h['probe']
            and sha(check/'receipt.json') == rev['check'] and all(
                sha(p/name) == digest for p,m in [(probe,q),(check,h),(review,rev)]
                for name,digest in m['outputs'].items()), 'Changed evidence')
    with (review/'groups.csv').open(encoding='utf-8') as stream:
        alerts = [r for r in csv.DictReader(stream) if r['status'].endswith('_review')]
    alerts.sort(key=lambda r:-float(r['offset_cm']))
    require(alerts, 'No flagged groups')
    bank = trial/'bank'
    registry = read(bank/'inputs.json')['photos']
    require(all(sha(bank/'sparse'/k) == digest for k,digest in read(bank/'bank.json')['sparse'].items()),
            'Changed camera parameters')
    model = pycolmap.Reconstruction(bank/'sparse')
    photos = sorted(model.images.values(), key=lambda im: im.name)
    names = [im.name for im in photos]
    frame = sel['frame']
    C = np.stack([im.projection_center() for im in photos]) @ frame['rotation'] * frame['scale'] + frame['offset']
    P = np.stack([im.camera.calibration_matrix() @ im.cam_from_world().rotation.matrix()
                  @ frame['rotation'] for im in photos])
    dims = np.array([(im.camera.width, im.camera.height) for im in photos])
    seen = {registry[n] for n in meta['names']}
    fresh = []
    for name in names:
        fresh.append(registry[name] not in seen)
        seen.add(registry[name])
    data = dict(np.load(matches/'rays.npz', allow_pickle=False))
    base = dict(np.load(probe/'probe.npz', allow_pickle=False))
    hashes = {}
    cv.setNumThreads(2)
    @lru_cache(maxsize=96)
    def load(original, j):
        name = meta['names'][j] if original else names[j]
        root = split/data['side'][j]/'high/images' if original else bank/'images'
        path = root/name
        require(path.resolve().is_relative_to(root.resolve()), 'Invalid source name')
        digest = sha(path)
        if original:
            require(digest == meta['images'][name], 'Source photo changed')
        else:
            require(photos[j].camera.model_name == 'PINHOLE' and digest not in meta['images'].values(),
                    'Camera or duplicate photo')
        img = cv.imread(str(path), cv.IMREAD_GRAYSCALE)
        require(img is not None and (original or tuple(dims[j]) == img.shape[::-1]), 'Invalid image')
        hashes[name] = digest
        return img
    all_ids = list(dict.fromkeys(int(i) for row in alerts for i in row['track_ids'].split()))
    out.mkdir(parents=True)
    np.savez_compressed(out/'cameras.npz', centre=C, projection=P)
    results = []
    for k in all_ids:
        obs = np.flatnonzero(data['track']==k)
        src = data['image'][obs]
        point = .5*(base['A'][k]+base['B'][k])
        origin = data['centre'][src].mean(0)
        views = candidates(point, origin, C, P, dims, np.array(fresh))
        for j, angle, predicted in views:
            image = load(False, j)
            votes = []
            for idx in obs:
                i = int(data['image'][idx])
                c, p = data['centre'][i], data['projection'][i]
                jac = warp(point, c, p, C[j], P[j])
                radius = int(np.clip(12 + .42*p[0].dot(p[0])**.5*np.sin(np.deg2rad(angle))
                                     /np.linalg.norm(point-c), 16, 64))
                found = locate(cv, load(True, i), image, data['uv'][idx], predicted, jac, radius)
                if found:
                    uv, score, gap = found
                    votes.append(dict(image=i, side=str(data['side'][i]), uv=uv.tolist(),
                                      score=float(score), gap=float(gap)))
            results.append(dict(track=k, image=j, angle=angle, predicted=predicted.tolist(),
                                votes=votes, match=consensus(votes)))
    write(out/'search.json',dict(names=names, photos=hashes, groups=alerts, results=results))
    write(out/'receipt.json',dict(review=sha(review/'receipt.json'), matches=sha(matches/'match.json'),
          probe=sha(probe/'receipt.json'), source=sha(bank/'bank.json'), code=sha(Path(__file__)),
          opencv=cv.__version__, outputs={n:sha(out/n) for n in ('search.json','cameras.npz')}))
    print(len(all_ids), 'tracks,', len(results), 'views,', sum(bool(t['match']) for t in results),
          'confirmed by both source sets')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('trial','split','matches','probe','check','review','out'):
        p.add_argument(name, type=Path)
    from .storage import parse_paths
    run(**vars(parse_paths(p)))

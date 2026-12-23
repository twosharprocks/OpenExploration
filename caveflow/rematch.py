"""Re-match a split's calibrated photographs without using any stored 3D tracks."""
import argparse
from collections import defaultdict
from pathlib import Path
import shutil

import numpy as np

from .photo_audit import inputs
from .recovery_mesh import read, sha, write
from .refine_evidence import require


def pairs(cameras, window):
    """Image order only. No pose or stored correspondence enters the candidate list."""
    streams = defaultdict(list)
    for i, key in enumerate(cameras):
        streams[key].append(i)
    for stream in streams.values():
        for j, i in enumerate(stream):
            for k in stream[j+1:j+window+1]:
                yield i, k


def detect(cv, image, limit):
    gray = cv.createCLAHE(clipLimit=2., tileGridSize=(8, 8)).apply(image)
    sift = cv.SIFT_create(nfeatures=limit, contrastThreshold=.015)
    key, desc = sift.detectAndCompute(gray, None)
    xy = np.array([p.pt for p in key], dtype=float).reshape(-1, 2)
    if desc is None:
        return xy, None
    return xy, np.sqrt(desc / np.maximum(desc.sum(axis=1, keepdims=True), 1.))


def mutual(cv, features, i, j):
    a, b = features[i], features[j]
    if min(len(a[0]), len(b[0])) < 12:
        return []
    matcher = cv.BFMatcher(cv.NORM_L2)
    def ratio(x, y):
        return {(m.queryIdx, m.trainIdx): m.distance/n.distance
                for m, n in matcher.knnMatch(x[1], y[1], k=2) if m.distance < .78*n.distance}
    ab, ba = ratio(a, b), ratio(b, a)
    edges = [(max(q, ba[v, u]), (i, u), (j, v))
             for (u, v), q in ab.items() if (v, u) in ba]
    if len(edges) < 12:
        return []
    pts = np.array([(a[0][u], b[0][v]) for _, (_, u), (_, v) in edges])
    # The fundamental matrix is estimated from pixels, never the test poses.
    F, mask = cv.findFundamentalMat(pts[:, 0], pts[:, 1], cv.FM_RANSAC, 1.5, .999, 3000)
    if F is None or mask is None or mask.sum() < 10:
        return []
    return [e for e, ok in zip(edges, mask.ravel()) if ok]


def components(edges, side):
    """Keep unambiguous tracks with distinct images and two views on each side."""
    groups = {}
    for _, a, b in sorted(edges):
        x = groups.setdefault(a, {a[0]: a})
        y = groups.setdefault(b, {b[0]: b})
        if x is y or x.keys() & y.keys():
            continue
        if len(x) < len(y):
            x, y = y, x
        x.update(y)
        for k in y.values():
            groups[k] = x
    tracks = []
    for node, group in groups.items():
        if len(group) >= 4 and node == min(group.values()):
            n = sum(side[i] == 'A' for i in group)
            if 2 <= n <= len(group)-2:
                tracks.append(sorted(group.values()))
    return sorted(tracks)


def run(trial, split, out, window=6, limit=2200):
    import cv2 as cv
    import pycolmap
    require(1 <= window <= 24 and 100 <= limit <= 6000, 'Check search limits')
    require(not out.exists() and all(not out.resolve().is_relative_to(p.resolve()) for p in (trial, split))
            and shutil.disk_usage(next(p for p in out.resolve().parents if p.exists())).free/2**30 > 52,
            'Choose fresh local output and preserve disk reserve')
    sel = inputs(trial, split)
    label = {n: key for key, names in sel['names'].items() for n in names}
    names = sorted(label)
    side = np.array([label[n] for n in names])
    frame = sel['frame']
    cv.setNumThreads(4)
    cv.setRNGSeed(361)
    recon = {s: pycolmap.Reconstruction(split/s/'high/sparse') for s in 'AB'}
    hashes, features, cameras, centres, projections = {}, [], [], [], []
    for name, s in zip(names, side):
        im = recon[s].find_image_with_name(name)
        path = split/s/'high/images'/name
        require(path.resolve().is_relative_to((split/s/'high/images').resolve()), 'Invalid frame path')
        hashes[name] = sha(path)
        image = cv.imread(str(path), cv.IMREAD_GRAYSCALE)
        require(image is not None and image.shape == (im.camera.height, im.camera.width)
                and im.camera.model_name == 'PINHOLE', 'Bad undistorted photo or calibration '+name)
        cameras.append(im.camera_id)
        centres.append(im.projection_center() @ frame['rotation'] * frame['scale'] + frame['offset'])
        projections.append(im.camera.calibration_matrix() @ im.cam_from_world().rotation.matrix()
                           @ np.array(frame['rotation']))
        features.append(detect(cv, image, limit))
    require(len(set(hashes.values())) == len(names), 'Duplicate images in split')
    print('Detected', sum(len(f[0]) for f in features), 'keypoints in', len(names), 'photos', flush=True)
    edges, stats = [], []
    for i, j in pairs(cameras, window):
        new = mutual(cv, features, i, j)
        edges.extend(new)
        stats.append((i, j, len(new)))
        if len(stats) % 300 == 0:
            print(len(stats), 'pairs', len(edges), 'edges', flush=True)
    tracks = components(edges, side)
    require(tracks, 'No four-view tracks')
    ids = np.repeat(np.arange(len(tracks)), list(map(len, tracks)))
    nodes = [node for t in tracks for node in t]
    uv = np.array([features[i][0][k] for i, k in nodes]) + .5  # COLMAP pixel centres
    out.mkdir(parents=True)
    np.savez_compressed(out/'rays.npz', track=ids, image=np.array([i for i, _ in nodes]),
                        uv=uv, centre=centres, projection=projections, side=side, camera=cameras,
                        pairs=stats)
    result = dict(selection=sha(split/'selection.json'), code=sha(Path(__file__)),
                  names=names, images=hashes, window=window, limit=limit, pairs=len(stats),
                  edges=len(edges), tracks=len(tracks), observations=len(ids), opencv=cv.__version__,
                  pycolmap=pycolmap.__version__, rays=sha(out/'rays.npz'))
    write(out/'match.json', result)
    print(len(tracks), 'new cross-split tracks', len(ids), 'observations')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('trial', 'split', 'out'):
        p.add_argument(name, type=Path)
    p.add_argument('--window', type=int, default=6)
    p.add_argument('--limit', type=int, default=2200)
    from .storage import parse_paths
    run(**vars(parse_paths(p)))

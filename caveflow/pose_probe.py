"""Probe drift by moving camera centres before independent ray intersections."""
import argparse
import csv
from pathlib import Path
import shutil

import numpy as np

from .blind_surface import verify
from .photo_audit import inputs
from .recovery_mesh import owner, read, sha, write
from .refine_evidence import require

SIZES = (2, 5, 10, 20, 50)
MODES = ('translation', 'ramp', 'bow', 'common')
LIMIT = .04


class Rays:
    """Build a linear ray intersection operator. Origins enter only during solve."""
    def __init__(self, data, side):
        image = data['image']
        select = data['side'][image] == side
        ids = data['track'][select]
        self.ids = ids
        self.image = image[select]
        self.uv = data['uv'][select]
        self.P = data['projection'][self.image]
        self.start = np.flatnonzero(np.r_[True, np.diff(ids) != 0])
        count = np.diff(np.r_[self.start, len(ids)])
        require(np.array_equal(ids[self.start], np.arange(data['track'].max()+1))
                and np.all(count >= 2), 'Incomplete track on '+side)
        uvw = np.column_stack([self.uv, np.ones(len(ids))])
        dirs = np.linalg.solve(self.P, uvw[..., None])[..., 0]
        dirs /= np.linalg.norm(dirs, axis=1, keepdims=True)
        self.ortho = np.eye(3) - dirs[:, :, None] * dirs[:, None, :]
        spread = np.zeros(len(count), bool)
        for n in np.unique(count):
            group = count == n
            rays = dirs[self.start[group, None] + np.arange(n)]
            spread[group] = (rays @ rays.transpose(0, 2, 1)).min((1, 2)) <= np.cos(np.deg2rad(3))
        lhs = np.add.reduceat(self.ortho, self.start, axis=0)
        self.conditioned = spread & (np.linalg.cond(lhs) < 1e5)
        self.inverse = np.linalg.pinv(lhs)

    def solve(self, centres):
        c = centres[self.image]
        rhs = np.add.reduceat(np.einsum('ijk,ik->ij', self.ortho, c), self.start, axis=0)
        x = np.einsum('ijk,ik->ij', self.inverse, rhs)
        uvw = np.einsum('ijk,ik->ij', self.P, x[self.ids] - c)
        uv = uvw[:, :2]/np.maximum(uvw[:, 2:], 1e-12)
        residual = np.linalg.norm(uv - self.uv, axis=1)
        error = np.maximum.reduceat(np.where(uvw[:, 2] > 0, residual, np.inf), self.start)
        return x, error, self.conditioned & (error <= 2.)


def profile(data, mode):
    require(mode in MODES, 'Unknown movement')
    if mode == 'common':
        return np.ones(len(data['centre']))
    weight = (data['side'] == 'A').astype(float)
    if mode != 'translation':
        for cam in np.unique(data['camera']):
            idx = np.flatnonzero(data['camera'] == cam)
            t = np.linspace(0., 1., len(idx))
            weight[idx] *= t if mode == 'ramp' else np.sin(np.pi*t)**2
        require(weight.max() > 1e-8, 'Insufficient views for pose sequence')
        weight /= weight.max()
    return weight


def groups(points, quality, valid, samples=None):
    """Choose one B feature per 5 cm cell by B reprojection quality alone."""
    chosen = np.flatnonzero(valid)
    chosen = chosen[np.argsort(quality[chosen], kind='stable')]
    _, first = np.unique(np.floor(points[chosen]/.05).astype(np.int64), axis=0, return_index=True)
    chosen = chosen[first]
    if samples is not None:
        from scipy.spatial import cKDTree
        d, idx = cKDTree(samples.reshape(-1, 3)).query(points[chosen])
        take = d <= .04
        return chosen[take], idx[take]//samples.shape[1]
    _, labels = np.unique(np.floor(points[chosen]/.4).astype(np.int64), axis=0, return_inverse=True)
    return chosen, labels.ravel()


def pool(delta, valid, idx, group, size):
    """Median vector within each group. Insufficient support stays missing."""
    keep = valid[idx]
    order = np.argsort(group[keep], kind='stable')
    ids = idx[keep][order]
    count = np.bincount(group[keep], minlength=size)
    result = np.full((size, 3), np.nan)
    end = count.cumsum()
    for n in np.unique(count[count >= 3]):
        rows = count == n
        j = ids[end[rows, None] - n + np.arange(n)]
        result[rows] = np.median(delta[j], axis=1)
    return result


def totals(distance, control, mask, limit=LIMIT):
    eligible = mask & np.isfinite(control)
    clean = eligible & (control <= limit)
    return dict(eligible=int(eligible.sum()), original_flags=int((eligible & ~clean).sum()),
                tests=int(clean.sum()*len(distance)), flagged=int((distance[:, clean] > limit).sum()),
                lost=int(np.isnan(distance[:, clean]).sum()))


def run(trial, split, matches, locked, check, out):
    require(not out.exists() and all(not out.resolve().is_relative_to(p.resolve())
            for p in (trial, split, matches, locked, check))
            and shutil.disk_usage(next(p for p in out.resolve().parents if p.exists())).free/2**30 > 52,
            'Choose a fresh local destination with sufficient free space')
    selection = inputs(trial, split)
    manifest = read(matches/'match.json')
    verify(split, locked)
    audit = read(check/'audit.json')
    require(manifest['selection'] == sha(split/'selection.json')
            and sha(matches/'rays.npz') == manifest['rays']
            and audit['lock'] == sha(locked/'lock.json')
            and audit['holdout'] == sha(split/'B/result.json')
            and sha(check/'results.npz') == audit['outputs']['results.npz'], 'Mismatched evidence')
    data = dict(np.load(matches/'rays.npz', allow_pickle=False))
    names = manifest['names']
    require(names == sorted(selection['names']['A']+selection['names']['B'])
            and all(n in selection['names'][s] and sha(split/s/'high/images'/n) == manifest['images'][n]
                    for n, s in zip(names, data['side'], strict=True)), 'Changed photos')
    with np.load(locked/'test.npz') as z:
        samples, section = z['xyz'], z['sections']
    with np.load(check/'results.npz') as old:
        confirmed = old['status'] == 'confirmed'
    A, B = Rays(data, 'A'), Rays(data, 'B')
    c = data['centre']
    a, ea, va = A.solve(c)
    b, eb, vb = B.solve(c)
    require(np.any(va & vb), 'No verified correspondences')
    bins = groups(b, eb, vb)
    patches = groups(b, eb, vb, samples)
    cells = int(bins[1].max())+1
    owners = owner(trial)
    labels = owners(pool(b, vb, *bins, cells)[np.bincount(bins[1]) >= 3])
    regions = np.full(cells, '', dtype=section.dtype)
    regions[np.bincount(bins[1]) >= 3] = labels
    def measure(delta, valid):
        return [pool(delta, valid, *bins, cells), pool(delta, valid, *patches, len(section))]
    ctrl = measure(a-b, va & vb)
    require(any(np.isfinite(x).any() for x in ctrl), 'Insufficient distributed features')
    vectors = [[], []]
    cases, accepted = [], []
    for mode in MODES:
        weight = profile(data, mode)
        for cm in SIZES:
            for axis in range(3):
                for sign in (-1, 1):
                    test = c + weight[:, None]*np.eye(3)[axis]*sign*cm/100
                    x, _, ok = A.solve(test)
                    y, _, other = B.solve(test) if mode == 'common' else (b, eb, vb)
                    valid = ok & other
                    if mode == 'common':
                        require(np.array_equal(valid, va & vb)
                                and np.allclose((x-y)[valid], (a-b)[valid], atol=1e-8, rtol=0),
                                'Common-mode control failed')
                    for v, shift in zip(vectors, measure(x-y, valid)):
                        v.append(shift)
                    cases.append((mode, cm, axis, sign))
                    accepted.append(int(valid.sum()))
    metrics = []
    for unit, control, raw, labels, mask in zip(
            ['cell', 'patch'], ctrl, vectors, [regions, section],
            [np.isin(regions, list(selection['groups'])), confirmed]):
        dist = np.linalg.norm(raw, axis=-1)
        baseline = np.linalg.norm(control, axis=-1)
        for mode in MODES:
            for size in SIZES:
                sample = dist[[m == mode and cm == size for m, cm, _, _ in cases]]
                for key in ['all', *sorted(set(labels[mask]))]:
                    chosen = mask if key == 'all' else mask & (labels == key)
                    metrics.append(dict(unit=unit, section=key, mode=mode, peak_cm=size,
                                        available=int(chosen.sum()), **totals(sample, baseline, chosen)))
    out.mkdir(parents=True)
    with (out/'rates.csv').open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(metrics[0]))
        writer.writeheader()
        writer.writerows(metrics)
    np.savez_compressed(out/'probe.npz', A=a, B=b, error_A=ea, error_B=eb, valid_A=va, valid_B=vb,
                        cells=bins[0], cell_group=bins[1], patches=patches[0], patch_group=patches[1],
                        cell_control=ctrl[0], patch_control=ctrl[1], cell=vectors[0], patch=vectors[1],
                        confirmed=confirmed, section=section, regions=regions, accepted=accepted)
    record = dict(matches=sha(matches/'match.json'), audit=sha(check/'audit.json'),
                  code=sha(Path(__file__)), tracks=len(a), usable=int((va & vb).sum()),
                  cases=cases, limit_m=LIMIT, outputs={n:sha(out/n) for n in ('rates.csv', 'probe.npz')})
    write(out/'receipt.json', record)
    print(len(a), 'tracks,', record['usable'], 'verified in both splits')
    for row in metrics:
        if row['section'] == 'all' and row['peak_cm'] == 10:
            print(row)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('trial', 'split', 'matches', 'locked', 'check', 'out'):
        p.add_argument(name, type=Path)
    from .storage import parse_paths
    run(**vars(parse_paths(p)))

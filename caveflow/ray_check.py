"""Check B landmarks against the A image rays even when A triangulation fails."""
import argparse
import csv
from pathlib import Path

import numpy as np

from .pose_probe import LIMIT, MODES, SIZES, Rays, pool, profile
from .recovery_mesh import read, sha, write
from .refine_evidence import require


def medians(values, start):
    """Reduce observations by track, independent of the number of photos per track."""
    count = np.diff(np.r_[start, len(values)])
    result = np.empty((len(start), values.shape[1]))
    for n in np.unique(count):
        mask = count == n
        result[mask] = np.median(values[start[mask, None]+np.arange(n)], axis=1)
    return result


def project(rays, centres, point, movement):
    v = point[rays.ids] - centres[rays.image]
    q = np.einsum('ijk,ik->ij', rays.P, v)
    uv = q[:, :2]/np.maximum(q[:, 2:], 1e-12)
    px = np.linalg.norm(uv-rays.uv, axis=1)
    miss = np.linalg.norm(np.einsum('ijk,ik->ij', rays.ortho, v), axis=1)
    # A landmark behind the camera contradicts its recorded observation.
    values = np.column_stack((miss, px, movement[rays.image]))
    values[q[:, 2] <= 0, :2] = np.inf
    return medians(values, rays.start)


def evaluate(data, base, cases):
    centres = data['centre']
    rays = Rays(data, 'A')
    units = {'patch': (base['patches'], base['patch_group'], len(base['section'])),
             'cell': (base['cells'], base['cell_group'], len(base['regions']))}
    result = {k: [] for k in units}
    weights = {mode: profile(data, mode) for mode in MODES}
    for mode, size, axis, sign in [('translation', 0, 0, 1), *cases]:
        motion = weights[mode]*size/100
        shift = np.eye(3)[axis]*sign*motion[:, None]
        b = base['B']
        if mode == 'common':
            b = b+shift[0]
        measured = project(rays, centres+shift, b, motion)
        for unit, args in units.items():
            result[unit].append(pool(measured, base['valid_B'], *args))
    return {k: np.stack(v) for k, v in result.items()}


def compare(control, raw, projection, mask, limit=LIMIT):
    """Never interpret loss of triangulation as detection or a clean pass."""
    baseline = np.linalg.norm(control, axis=-1)
    offsets = np.linalg.norm(raw, axis=-1)
    available = mask & np.isfinite(baseline)
    bad = (baseline > limit) | (projection[0, :, 0] > limit)
    valid = available & ~bad
    shifts = projection[1:, :, 2]
    cross = projection[1:, :, 0] > limit
    hit = offsets > limit
    lost = np.isnan(offsets)
    both = hit | cross
    def stats(subset):
        return dict(tests=int(subset.sum()), triangulated=int((subset & hit).sum()),
                    lost=int((subset & lost).sum()), recovered=int((subset & lost & cross).sum()),
                    combined=int((subset & both).sum()),
                    unresolved=int((subset & lost & ~cross).sum()))
    keep = np.broadcast_to(valid, hit.shape)
    local = stats(keep & (shifts >= .05-1e-10))
    return dict(eligible=int(available.sum()), original_flags=int((available & bad).sum()),
                **stats(keep), **{'local_'+k: v for k, v in local.items()})


def run(matches, probe, out):
    require(not out.exists() and all(not out.resolve().is_relative_to(p.resolve())
            for p in (matches, probe)), 'Use a new destination outside inputs')
    meta = read(probe/'receipt.json')
    require(sha(matches/'match.json') == meta['matches']
            and sha(matches/'rays.npz') == read(matches/'match.json')['rays']
            and sha(probe/'probe.npz') == meta['outputs']['probe.npz']
            and sha(probe/'rates.csv') == meta['outputs']['rates.csv']
            and meta['limit_m'] == LIMIT, 'Mismatched probe')
    data = dict(np.load(matches/'rays.npz', allow_pickle=False))
    base = dict(np.load(probe/'probe.npz', allow_pickle=False))
    cases = meta['cases']
    stats = evaluate(data, base, cases)
    with (probe/'rates.csv').open(encoding='utf-8') as stream:
        selected = {r['section'] for r in csv.DictReader(stream) if r['unit'] == 'cell'}
    rows = []
    for unit, values in stats.items():
        labels = base['section' if unit == 'patch' else 'regions']
        allowed = base['confirmed'] if unit == 'patch' else np.isin(labels, list(selected))
        for mode in MODES:
            for size in SIZES:
                idx = np.array([m == mode and c == size for m, c, _, _ in cases])
                pr = values[np.r_[True, idx]]
                if mode == 'common':
                    require(np.allclose(pr[:, :, :2], pr[:1, :, :2], equal_nan=True, atol=1e-7, rtol=0),
                            'Shared translation changed projected evidence')
                for section in ['all', *sorted(set(labels[allowed]))]:
                    chosen = allowed if section == 'all' else allowed & (labels == section)
                    row = compare(base[unit+'_control'], base[unit][idx], pr, chosen)
                    rows.append(dict(unit=unit, section=section, mode=mode, peak_cm=size, **row))
    out.mkdir(parents=True)
    with (out/'rates.csv').open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    np.savez_compressed(out/'projection.npz', **stats)
    write(out/'receipt.json', dict(probe=sha(probe/'receipt.json'), code=sha(Path(__file__)),
          channels=['perpendicular_m', 'reprojection_px', 'imposed_motion_m'],
          outputs={n:sha(out/n) for n in ('rates.csv', 'projection.npz')}))
    for row in rows:
        if row['section'] == 'all' and row['unit'] == 'patch' and row['peak_cm'] == 10:
            print(row)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('matches', 'probe', 'out'):
        p.add_argument(name, type=Path)
    from .storage import parse_paths
    run(**vars(parse_paths(p)))

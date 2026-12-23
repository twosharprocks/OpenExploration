"""Review real feature offsets and sensitivity to viewing angle on untouched photos."""
import argparse
import csv
from pathlib import Path
import numpy as np

from .pose_probe import LIMIT, Rays, pool
from .recovery_mesh import read, sha, write
from .refine_evidence import require


def angles(rays):
    # Use directions, not the geometry being tested. P is K times a rotation.
    uv = np.column_stack((rays.uv, np.ones(len(rays.uv))))
    v = np.linalg.solve(rays.P, uv[..., None])[..., 0]
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    count = np.diff(np.r_[rays.start, len(v)])
    result = np.empty(len(count))
    for n in np.unique(count):
        mask = count == n
        x = v[rays.start[mask, None] + np.arange(n)]
        result[mask] = (x @ x.transpose(0, 2, 1)).min((1, 2))
    return np.degrees(np.arccos(np.clip(result, -1, 1)))


def report(matches, probe, check, out):
    require(not out.exists() and all(not out.resolve().is_relative_to(p.resolve())
            for p in (matches, probe, check)), 'Choose fresh output')
    m = read(matches/'match.json')
    q = read(probe/'receipt.json')
    h = read(check/'receipt.json')
    require(sha(matches/'match.json') == q['matches'] and sha(probe/'receipt.json') == h['probe']
            and sha(matches/'rays.npz') == m['rays'] and q['limit_m'] == LIMIT
            and all(sha(root/name) == digest for root, item in [(probe, q), (check, h)]
                    for name, digest in item['outputs'].items()), 'Evidence changed')
    d = dict(np.load(matches/'rays.npz', allow_pickle=False))
    b = dict(np.load(probe/'probe.npz', allow_pickle=False))
    r = dict(np.load(check/'projection.npz', allow_pickle=False))
    with (probe/'rates.csv').open(encoding='utf-8') as stream:
        selected = {row['section'] for row in csv.DictReader(stream) if row['unit'] == 'cell'}
    valid = b['valid_A'] & b['valid_B']
    spread = np.minimum(angles(Rays(d, 'A')), angles(Rays(d, 'B')))
    delta = b['A'] - b['B']
    rows, sweep = [], []
    for unit in ['cell', 'patch']:
        labels = b['regions' if unit == 'cell' else 'section']
        chosen = np.isin(labels, list(selected)) if unit == 'cell' else b['confirmed']
        link, group = b['cells' if unit == 'cell' else 'patches'], b[unit+'_group']
        distance = np.linalg.norm(b[unit+'_control'], axis=-1)
        miss, px = r[unit][0, :, :2].T
        flags = ((distance > LIMIT) | (miss > LIMIT)) & np.isfinite(distance)
        for angle in [3, 5, 6, 8, 10, 12]:
            v = pool(delta, valid & (spread >= angle-1e-8), link, group, len(labels))
            off = np.linalg.norm(v, axis=1)
            if angle == 3:
                require(np.allclose(off, distance, equal_nan=True), 'Original groups changed')
            sweep.append(dict(unit=unit, angle=angle, measured=int(np.isfinite(off[chosen]).sum()),
                              flags_3d=int((off[chosen] > LIMIT).sum()),
                              rechecked_flags=int((flags & chosen & np.isfinite(off)).sum())))
        for i in np.flatnonzero(chosen):
            ids = link[(group == i) & valid[link]]
            enough = np.isfinite(distance[i])
            status = 'insufficient'
            if enough:
                status = ('ray_review' if miss[i] > LIMIT else
                          'depth_review' if distance[i] > LIMIT else 'within_limit')
            rows.append(dict(unit=unit, section=labels[i], group=int(i), status=status, tracks=len(ids),
                             offset_cm=round(distance[i]*100, 3) if enough else '',
                             ray_cm=round(miss[i]*100, 3) if np.isfinite(miss[i]) else '',
                             pixels=round(px[i], 3) if np.isfinite(px[i]) else '',
                             angle_deg=round(np.median(spread[ids]), 2) if len(ids) else '',
                             track_ids=' '.join(map(str, ids))))
    out.mkdir(parents=True)
    for file, table in [('groups.csv', rows), ('angles.csv', sweep)]:
        with (out/file).open('w', encoding='utf-8', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(table[0]))
            writer.writeheader()
            writer.writerows(table)
    write(out/'receipt.json', dict(code=sha(Path(__file__)), check=sha(check/'receipt.json'),
          outputs={name:sha(out/name) for name in ('groups.csv', 'angles.csv')}))
    print(sweep[:6])


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('matches', 'probe', 'check', 'out'):
        p.add_argument(name, type=Path)
    from .storage import parse_paths
    report(**vars(parse_paths(p)))

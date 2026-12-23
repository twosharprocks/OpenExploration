"""Summarise simulated distortions without consulting a reference mesh."""
import argparse
import csv
from pathlib import Path

import numpy as np

from .distortion import MODES, SIZES
from .recovery_mesh import read, sha, write
from .refine_evidence import require


def load_arrays(path):
    with np.load(path, allow_pickle=False) as data:
        return dict(data)


def counts(hold, alert, confirmed, baseline, limit=.04):
    """Compare identical populations. Missing features fall back to geometry."""
    safe = confirmed & ~(baseline > limit)
    eligible = safe & np.isfinite(baseline)
    union = hold | alert
    def measure(mask):
        return dict(tests=int(mask.sum()) * len(hold),
                    surface=int(hold[:, mask].sum()), combined=int(union[:, mask].sum()))
    return dict(tests=int(confirmed.sum()) * len(hold), surface=int(hold[:, confirmed].sum()),
                **{k+'_'+name: value for k, mask in [('paired', safe), ('linked', eligible)]
                   for name, value in measure(mask).items()})


def summarize(root, out, tracks=None):
    sources = [root] + ([tracks] if tracks else [])
    require(not out.exists() and all(not out.resolve().is_relative_to(p.resolve()) for p in sources),
            'Choose a new report directory outside the inputs')
    receipt = read(root/'receipt.json')
    digest = sha(root/'receipt.json')
    for name in ['protocol.json', 'control.npz', *(m+'.npz' for m in MODES)]:
        require(sha(root/name) == receipt['files'].get(name), 'Changed input '+name)
    protocol = read(root/'protocol.json')
    require(protocol['sizes_cm'] == list(SIZES) and protocol['modes'] == list(MODES)
            and protocol['signs'] == [-1, 1], 'Unsupported test design')
    ctrl = load_arrays(root/'control.npz')
    sections = ctrl['section']
    confirmed = ctrl['status'] == 'confirmed'
    base = np.full(len(confirmed), np.nan)
    features = {}
    other = None
    if tracks:
        other = read(tracks/'summary.json')
        require(other['benchmark'] == digest and other['arrays'] == sha(tracks/'tracks.npz')
                and other['threshold_m'] == .04, 'Incorrect feature run')
        features = load_arrays(tracks/'tracks.npz')
        base = features['baseline']
        require(base.shape == confirmed.shape, 'Feature count mismatch')
    groups = {'all': np.ones(len(base), bool)}
    groups.update({str(k): sections == k for k in np.unique(sections)})
    controls = {}
    for section, mask in groups.items():
        controls[section] = dict(patches=int(mask.sum()), confirmed=int((confirmed & mask).sum()),
                                 eligible=int((mask & confirmed & np.isfinite(base)).sum()),
                                 alerted=int((mask & confirmed & (base > .04)).sum()))
    rows = []
    arrays = {}
    for mode in MODES:
        d = load_arrays(root/(mode+'.npz'))
        hold = d['status'] != 'confirmed'
        require(hold.shape == (2*len(SIZES), len(base)) and
                np.array_equal(d['signed_cm'], np.outer(SIZES, [-1, 1]).ravel()), 'Unexpected ordering')
        err = features.get(mode, np.full(hold.shape, np.nan))
        require(err.shape == hold.shape and np.all(np.isfinite(err) == np.isfinite(base)),
                'Inconsistent feature coverage')
        arrays[mode] = (hold, err > .04, d['shift_cm'])
    arrays['rigid'] = tuple(np.stack(parts, axis=1).reshape(-1, len(base))
                            for parts in zip(*(arrays[m] for m in ('east', 'north', 'up'))))
    for mode, (hold, alert, shift) in arrays.items():
        width = len(hold)//len(SIZES)
        for i, cm in enumerate(SIZES):
            idx = slice(width*i, width*(i+1))
            for section, mask in groups.items():
                keep = confirmed & mask
                move = shift[idx][:, keep]
                rows.append(dict(section=section, mode=mode, size_cm=cm,
                                 median_cm=float(np.median(move)) if move.size else None,
                                 **counts(hold[idx], alert[idx], keep, base)))
    sweep = []
    if tracks:
        for cm in (2, 3, 4, 5, 7, 10):
            ok = base <= cm/100
            changes = features['tangent'][:, ok] > cm/100
            sweep.append(dict(limit_cm=cm, tested=int(np.isfinite(base).sum()),
                              flagged=int((base > cm/100).sum()), tests_per_size=int(2*ok.sum()),
                              detections=changes.reshape(len(SIZES), 2*int(ok.sum())).sum(1).tolist()))
    out.mkdir(parents=True)
    with (out/'rates.csv').open('w', newline='', encoding='utf-8') as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    result = dict(benchmark=digest, features=other, controls=controls, rows=rows, sweep=sweep,
                  rates_sha256=sha(out/'rates.csv'), code=sha(Path(__file__)))
    write(out/'summary.json', result)
    print(controls)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('benchmark', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--tracks', type=Path)
    from .storage import parse_paths
    args = parse_paths(parser, exports="output")
    summarize(args.benchmark, args.output, args.tracks)

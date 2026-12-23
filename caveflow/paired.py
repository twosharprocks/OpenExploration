"""Compare surface trials on identical reference samples, in a common metric frame."""
import argparse
from pathlib import Path
import numpy as np
from .__main__ import sha, write


def compare(before, after, threshold):
    """Tuple order is reference samples, reference-to-mesh, mesh-to-reference."""
    pts, old, old_forward = before
    other, new, new_forward = after
    if (not np.isfinite(threshold) or threshold <= 0 or not np.array_equal(pts, other)
            or pts.ndim != 2 or pts.shape[1] != 3 or not np.isfinite(pts).all()
            or old.shape != (len(pts),) or new.shape != old.shape):
        raise ValueError("Require identical ordered XYZ samples, distances and a positive limit")
    for v in (old, new, old_forward, new_forward):
        if v.ndim != 1 or not v.size or not np.isfinite(v).all() or (v < 0).any():
            raise ValueError("Expected finite non-negative distance vectors")
    was, now = old <= threshold, new <= threshold

    def metrics(mask, errors):
        return dict(coverage=float(mask.mean()), median_m=float(np.median(errors)),
                    p95_m=float(np.percentile(errors, 95)))
    a = metrics(was, old_forward)
    b = metrics(now, new_forward)
    gain = int((now & ~was).sum())
    loss = int((was & ~now).sum())
    changed = [b['coverage']-a['coverage'], a['median_m']-b['median_m'], a['p95_m']-b['p95_m']]
    return dict(n=len(old), limit_m=threshold, before=a, after=b, gained=gain, lost=loss,
                retained_fraction=float(now[was].mean()) if was.any() else None,
                status='IMPROVED' if min(changed) >= 0 and max(changed) > 0 else 'REVIEW')


def read(path, key):
    prefix = key + '_' if key else ''
    with np.load(path, allow_pickle=False) as z:
        return z['reference_points'], z[prefix+'reverse'], z[prefix+'forward']


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for k in ('before', 'after', 'output'):
        p.add_argument(k, type=Path)
    p.add_argument('--before-key', default='')
    p.add_argument('--after-key', default='')
    p.add_argument('--limit-m', type=float, required=True)
    from .storage import parse_paths
    args = parse_paths(p, exports="output")
    try:
        result = compare(read(args.before, args.before_key),
                         read(args.after, args.after_key), args.limit_m)
        write(args.output, dict(result=result, code=sha(Path(__file__)),
              before=sha(args.before), after=sha(args.after),
              before_key=args.before_key, after_key=args.after_key))
        print(result)
    except (OSError, ValueError, KeyError) as e:
        p.error(str(e))


if __name__ == '__main__':
    main()

"""Check a camera trajectory against a metric reference by withholding consecutive groups."""
import argparse
import json
from pathlib import Path

import numpy as np

from .__main__ import sha, write
from .progress_closure import compare_centres, quantiles
from .refine_evidence import require


def evaluate(rows, folds=3, metres=.10, degrees=2.):
    """Withhold each station or exposure group once, including all its cameras."""
    require(isinstance(rows, list) and rows and all(isinstance(x, dict) for x in rows),
            "Expected a nonempty array of observations")
    require(type(folds) is int and 2 <= folds <= 20, "Use 2 to 20 folds")
    require(np.isfinite(metres) and np.isfinite(degrees) and metres > 0 and 0 < degrees <= 180,
            "Invalid camera tolerances")
    names = [x["id"] for x in rows]
    require(all(isinstance(k, str) and k.strip() for k in names) and len(set(names)) == len(names),
            "Require distinct camera observation IDs")
    groups = [x["group"] for x in rows]
    require(all(type(k) is int for k in groups) and len(set(groups)) >= folds,
            "Need an integer exposure group per observation and at least one group per fold")
    groups = np.asarray(groups)
    def array(key, shape):
        data = np.asarray([row[key] for row in rows], float)
        require(data.shape == (len(rows), *shape) and np.isfinite(data).all(), "Check " + key)
        if len(shape) == 2:
            require(np.allclose(data @ data.transpose(0, 2, 1), np.eye(3), atol=1e-5, rtol=0)
                    and (np.linalg.det(data) > 0).all(), "Expected proper camera-to-world rotations")
        return data
    x, y = array("local", (3,)), array("reference_m", (3,))
    r1, r2 = array("rotation", (3,3)), array("reference_rotation", (3,3))
    reports = []
    for held in np.array_split(np.unique(groups), folds):
        control = ~np.isin(groups, held)
        (scale, _, _), delta, angles = compare_centres(x, y, r1, r2, control)
        errors = np.linalg.norm(delta, axis=1)
        checks = [dict(id=names[j], group=int(groups[j]), error_m=float(errors[j]),
                       angle_deg=float(angles[j])) for j in np.flatnonzero(~control)]
        dist, turn = quantiles(errors[~control]), quantiles(angles[~control])
        reports.append(dict(groups=held.tolist(), fit=int(control.sum()), scale=float(scale),
                            checks=checks, centres_m=dist, angles_deg=turn,
                            within_limits=bool(dist["p90"] <= metres and turn["p90"] <= degrees)))
    return dict(cameras=len(rows), groups=len(set(groups)), folds=reports,
                limits=dict(p90_m=metres, p90_deg=degrees),
                within_limits=all(row["within_limits"] for row in reports),
                scope="Camera repeatability only. No geometry or loop closure approved.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--folds", type=int, default=3)
    parser.add_argument("--metres", type=float, default=.10)
    parser.add_argument("--degrees", type=float, default=2.)
    from .storage import parse_paths
    args = parse_paths(parser, raw="input", exports="output")
    try:
        digest = sha(args.input)
        rows = json.loads(args.input.read_text(encoding="utf8"))
        report = evaluate(rows, args.folds, args.metres, args.degrees)
        require(sha(args.input) == digest, "Input changed")
        write(args.output, dict(input_sha256=digest, **report))
    except (ValueError, TypeError, KeyError, OSError, OverflowError, np.linalg.LinAlgError) as exc:
        parser.error(str(exc))
    print("Within camera limits" if report["within_limits"] else "Review camera discrepancies")
    return 0 if report["within_limits"] else 2


if __name__ == "__main__":
    raise SystemExit(main())

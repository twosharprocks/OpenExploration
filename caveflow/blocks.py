"""Spatially blocked placement checks. Never modify the input frames."""
import numpy as np


def trimmed_fit(source, reference, *, trim=0.15, iterations=6):
    """Fit one positive similarity to training rows. Return row matrix and offset."""
    x, y = np.asarray(source, float), np.asarray(reference, float)
    if (x.ndim != 2 or x.shape[1] != 3 or x.shape != y.shape or len(x) < 4
            or not np.isfinite(x).all() or not np.isfinite(y).all()
            or not 0 <= trim < .5 or iterations < 1):
        raise ValueError("Use at least four finite XYZ pairs, 0 <= trim < 0.5 and positive iterations")
    use = np.ones(len(x), bool)
    if trim:
        radius = np.linalg.norm(x - np.median(x, axis=0), axis=1)
        use = radius <= 5 * np.median(radius)
    for step in range(iterations):
        if use.sum() < 4:
            raise ValueError("Too few training points after screening")
        a, b = x[use], y[use]
        p, q = a-a.mean(0), b-b.mean(0)
        u, sv, vt = np.linalg.svd(p.T @ q)
        if sv[1] <= 1e-8 * sv[0]:
            raise ValueError("Degenerate training geometry")
        if np.linalg.det(u @ vt) < 0:
            u[:, -1] *= -1
            sv[-1] *= -1
        matrix = (sv.sum() / (p*p).sum()) * (u @ vt)
        offset = b.mean(0) - a.mean(0) @ matrix
        if step+1 < iterations and trim:
            errors = np.linalg.norm(x @ matrix + offset - y, axis=1)
            use = errors <= np.quantile(errors, 1-trim)
    return matrix, offset, use


def blocked(source, reference, groups, *, guard=0., trim=.15):
    """Withhold each physical group and neighbours closer than guard (reference units).

    Predictions from different groups belong to different fits. Compare endpoints
    within the same group only. All test rows, including extreme outliers, survive.
    """
    x, y = np.asarray(source, float), np.asarray(reference, float)
    keys = np.asarray(groups)
    if (x.shape != y.shape or x.ndim != 2 or x.shape[1] != 3
            or keys.shape != (len(x),) or not np.isfinite(x).all()
            or not np.isfinite(y).all() or not np.isfinite(guard) or guard < 0
            or keys.dtype.kind not in "iuU" or any(not str(v).strip() for v in keys)
            or len(np.unique(keys)) < 2):
        raise ValueError("Need finite matched XYZ, at least two groups and a nonnegative guard")
    predictions = np.empty_like(x)
    audit = []
    for key in np.unique(keys):
        test = keys == key
        train = ~test
        if guard:
            for pt in y[test]:
                train &= np.linalg.norm(y - pt, axis=1) >= guard
        matrix, offset, used = trimmed_fit(x[train], y[train], trim=trim)
        predictions[test] = x[test] @ matrix + offset
        audit.append(dict(group=key.item(), test=int(test.sum()), guarded=int((~test & ~train).sum()),
                          fitted=int(used.sum()), trimmed=int((~used).sum()),
                          matrix=matrix.tolist(), offset=offset.tolist()))
    return predictions, audit

"""Adjust station coordinates from signed slope or paired water depths."""
import csv
import math
import numpy as np


def rows(path, required, optional=()):
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames or []
        if (not set(required) <= set(fields) or len(fields) != len(set(fields))
                or set(fields) - set(required) - set(optional)):
            raise ValueError(f"Expected {required}, optional {optional}. Got {fields}")
        for line, row in enumerate(reader, 2):
            if None in row or None in row.values():
                raise ValueError(f"Malformed row {line}")
            yield {k: v.strip() for k, v in row.items()}


def number(x):
    value = float(x)
    if not math.isfinite(value):
        raise ValueError("Numbers must be finite")
    return value


def vector(r):
    length, az = number(r["length_m"]), number(r["bearing_deg"])
    if length <= 0 or not 0 <= az < 360:
        raise ValueError("Check length and bearing")
    depths = [r.get(k) for k in ("depth_from_m", "depth_to_m")]
    if r.get("inclination_deg") and not any(depths):
        slope = number(r["inclination_deg"])
        if abs(slope) > 90:
            raise ValueError("Inclination outside -90 to +90")
        dz = length * math.sin(math.radians(slope))
    elif all(depths) and not r.get("inclination_deg"):
        start, end = map(number, depths)
        dz = start - end
        if min(start, end) < 0 or abs(dz) > length:
            raise ValueError("Check positive-down depths against slope length")
    else:
        raise ValueError("Use inclination OR two depths on each leg")
    run = math.sqrt(max(0, length**2 - dz**2))
    return [run * math.sin(math.radians(az)), run * math.cos(math.radians(az)), dz]


def solve(path, limit, aliases=None):
    names, edges, vectors, sigmas = {}, [], [], []
    ties, applied = {}, []
    if aliases is not None:
        for row in rows(aliases, ["shot", "endpoint", "original", "canonical", "evidence"]):
            key = (int(row["shot"]), row["endpoint"])
            if (not all(row.values()) or key in ties or key[0]<1
                    or key[1] not in ("from", "to") or row["original"]==row["canonical"]):
                raise ValueError("Check duplicate, incomplete or invalid alias entries")
            ties[key] = row
    for r in rows(path, ["from", "to", "length_m", "bearing_deg"],
                  ["inclination_deg", "depth_from_m", "depth_to_m", "sigma_m"]):
        for side in ("from", "to"):
            tie = ties.pop((len(edges)+1, side), None)
            if tie:
                if tie["original"] != r[side]:
                    raise ValueError(f"Alias does not match source ID at shot {tie['shot']}")
                r[side] = tie["canonical"]
                applied.append(tie)
        a, b = r["from"], r["to"]
        if not a or not b or a == b:
            raise ValueError(f"Invalid station IDs {a!r}, {b!r}")
        edges.append([names.setdefault(k, len(names)) for k in (a, b)])
        vectors.append(vector(r))
        sigmas.append(number(r.get("sigma_m") or 1))
    if ties:
        raise ValueError("Alias references absent shot")
    n = len(names)
    if not n or min(sigmas) <= 0 or limit <= 0:
        raise ValueError("Supply shots, positive uncertainties and a positive threshold")
    if n > 2000 or n * len(edges) > 8_000_000:
        raise ValueError("Pilot too large for dense least squares. Use a sparse survey solver.")
    groups = list(range(n))
    for i, j in edges:
        if groups[i] != groups[j]:
            groups = [groups[i] if g == groups[j] else g for g in groups]
    count = len(set(groups))
    if count != 1:
        raise ValueError(f"{count} disconnected components. Split by ID or verify explicit ties.")
    e = np.array(edges)
    a = np.zeros((len(e), n))
    a[np.arange(len(e)), e[:, 0]] = -1
    a[np.arange(len(e)), e[:, 1]] = 1
    w = 1 / np.array(sigmas)[:, None]
    xyz, _, rank, _ = np.linalg.lstsq(a[:, 1:] * w, np.array(vectors) * w, rcond=None)
    if rank != n - 1:
        raise ValueError("Network underdetermined")
    xyz = np.vstack(([0., 0., 0.], xyz))
    err = a @ xyz - vectors
    norms = np.linalg.norm(err, axis=1)
    loops = len(e) - n + 1
    # Independent cycles from a spanning tree, before any adjustment
    tree = [[] for _ in range(n)]
    raw = [None] * n
    raw[0] = np.zeros(3)
    for k, (i, j) in enumerate(e):
        tree[i].append((j, k, 1))
        tree[j].append((i, k, -1))
    todo, used = [0], set()
    while todo:
        i = todo.pop()
        for j, k, sign in tree[i]:
            if raw[j] is None:
                raw[j] = raw[i] + sign * np.array(vectors[k])
                todo.append(j)
                used.add(k)
    closure = {str(k+1): float(np.linalg.norm(raw[j]-raw[i]-vectors[k]))
               for k, (i, j) in enumerate(e) if k not in used}
    metrics = dict(stations=n, legs=len(e), origin=next(iter(names)), cycles=loops,
                   applied_aliases=applied,
                   raw_cycle_misclosures_m=closure, corrections_xyz_m=err.tolist(),
                   max_adjustment_m=float(norms.max()), threshold_m=limit,
                   status="REVIEW" if max([*closure.values(), *norms]) > limit
                   else ("NO LOOPS" if not loops else "LOOP SCREEN PASSED"))
    return xyz, e, list(names), metrics


CONTROL_FIELDS = "id role x y z east_m north_m up_m".split()


def control_fit(controls, limit, scale, *, preview=False):
    """Compute the same proper rotation for interactive inspection and CLI registration."""
    fields = CONTROL_FIELDS
    ids = [r["id"] for r in controls]
    if not all(ids) or len(set(ids)) != len(ids):
        raise ValueError("Use distinct control IDs")
    if any(r["role"] not in ("fit", "check") for r in controls):
        raise ValueError("Unknown control role")
    fit = np.array([r["role"] == "fit" for r in controls], dtype=bool)
    if fit.sum() < 3 or (not preview and (~fit).sum() < 2) or not math.isfinite(limit) or limit <= 0:
        raise ValueError("Need 3 fit and 2 independent checks minimum and positive tolerance")
    values = np.array([[number(r[k]) for k in fields[2:]] for r in controls])
    src, dst = values[:, :3], values[:, 3:]
    for points in (src, dst):
        if len(np.unique(points, axis=0)) != len(points):
            raise ValueError("Repeated control coordinates")
        s = np.linalg.svd(points[fit] - points[fit].mean(0), compute_uv=False)
        if s[1] <= 1e-4*s[0]:
            raise ValueError("Controls are too close to collinear")
    x0, y0 = src[fit].mean(0), dst[fit].mean(0)
    x, y = src[fit]-x0, dst[fit]-y0
    u, _, vt = np.linalg.svd(x.T @ y)
    u[:, -1] *= np.sign(np.linalg.det(u @ vt))
    rot = u @ vt
    factor = float(((x @ rot)*y).sum()/(x*x).sum()) if scale else 1.
    if not math.isfinite(factor) or factor <= 0:
        raise ValueError("Unusable scale")
    m = factor * rot
    t = y0 - x0 @ m
    errors = np.linalg.norm(src @ m + t - dst, axis=1)
    info = dict(scale=factor, row_matrix=m.tolist(), translation_m=t.tolist(),
                residuals_m=dict(zip(ids, errors.tolist())),
                checks=[i for i, b in zip(ids, fit) if not b],
                max_check_m=float(errors[~fit].max()) if (~fit).any() else None, threshold_m=limit)
    if not np.isfinite(errors).all() or (not preview and errors.max() > limit):
        raise ValueError(f"Registration rejected. Review all residuals in metres {info}")
    return m,t,info


def register(xyz, path, limit, scale):
    m,t,info=control_fit(list(rows(path, CONTROL_FIELDS)),limit,scale)
    return xyz @ m + t, info

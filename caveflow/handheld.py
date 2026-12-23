"""Localise gravity-levelled camera bearings against measured 3D landmarks.

Coordinates are right handed, Z up. Positive yaw turns local +X toward +Y.
No motion model, scale estimation or update to the reference is involved.
"""
from dataclasses import dataclass

import numpy as np
from scipy.optimize import least_squares


@dataclass
class Fix:
    centre: np.ndarray
    yaw: float  # radians
    inliers: np.ndarray
    errors: np.ndarray  # radians for all observations


def _turn(ray, yaw):
    c, s = np.cos(yaw), np.sin(yaw)
    x, y, z = ray.T
    return np.column_stack((c*x-s*y, s*x+c*y, z))


def _pairs(p, b, min_spacing, limit):
    i, j = np.triu_indices(len(p), 1)
    swap = abs(b[i, 2]) > abs(b[j, 2])
    i, j = np.where(swap, j, i), np.where(swap, i, j)
    d = p[i] - p[j]
    # The ranges solve a linear height equation and a quadratic for distance.
    keep = (abs(b[j, 2]) > .045) & (np.linalg.norm(d[:, :2], axis=1) > min_spacing)
    i, j, d = i[keep], j[keep], d[keep]
    dot = np.sum(b[i]*b[j], axis=1)
    slope, intercept = b[i, 2]/b[j, 2], -d[:, 2]/b[j, 2]
    a = 1 + slope**2 - 2*dot*slope
    h = intercept*(slope-dot)
    disc = h*h - a*(intercept**2 - np.sum(d*d, axis=1))
    for sign in (1, -1):
        u = (-h + sign*np.sqrt(np.maximum(0, disc))) / np.maximum(a, 1e-9)
        v = slope*u + intercept
        raw = b[i]*u[:, None] - b[j]*v[:, None]
        yaw = np.arctan2(d[:, 1], d[:, 0]) - np.arctan2(raw[:, 1], raw[:, 0])
        good = (disc >= 0) & (u > 0) & (v > 0) & (u < limit) & (v < limit)
        yield p[i[good]] - _turn(b[i[good]], yaw[good])*u[good, None], yaw[good]


def solve_levelled(points, bearings, *, min_count=6, angle_deg=3.,
                   min_spacing=.12, limit=8., min_span_deg=25.):
    """Estimate a handheld fix in metres from independent features in one frame.

    Supply one hypothesis per feature, strongest first. At most 80 features
    seed poses. All are scored. Reject narrow viewing cones and weak support.
    A fix still requires cross-frame validation before scientific use.
    """
    p, b = np.asarray(points, float), np.asarray(bearings, float)
    if p.ndim != 2 or p.shape[1] != 3 or p.shape != b.shape:
        raise ValueError("Expected paired N by 3 arrays")
    if min_count < 3 or not 0 < angle_deg < 90 or min_spacing <= 0 or limit <= 0 or not 0 < min_span_deg <= 180:
        raise ValueError("Invalid pose thresholds")
    n = np.linalg.norm(b, axis=1)
    if not np.isfinite(p).all() or not np.isfinite(n).all() or np.any(n < 1e-9):
        raise ValueError("Expected finite coordinates and nonzero rays")
    if len(p) < min_count:
        return None
    b = b/n[:, None]
    angle = np.radians(angle_deg)
    cut = 2*np.sin(angle/2)
    best, seed = 0., None
    for centres, yaws in _pairs(p[:80], b[:80], min_spacing, limit):
        for start in range(0, len(yaws), 256):
            x = centres[start:start+256]
            y = yaws[start:start+256]
            offsets = p[None, :, :]-x[:, None, :]
            dist = np.linalg.norm(offsets, axis=2)
            rays = offsets/np.maximum(1e-9, dist[:, :, None])
            bx, by, bz = b.T
            u, v, w = rays.transpose(2, 0, 1)
            dot = ((u*bx+v*by)*np.cos(y[:, None]) +
                   (v*bx-u*by)*np.sin(y[:, None]) + w*bz)
            score = np.sum(np.maximum(0., 1.-2*(1.-dot)/cut**2)*(dist < limit), axis=1)
            i = np.argmax(score)
            if score[i] > best:
                best, seed = score[i], np.r_[x[i], y[i]]
    if seed is None:
        return None

    def residual(par):
        vec = p-par[:3]
        length = np.linalg.norm(vec, axis=1)
        return vec/np.maximum(length[:, None], 1e-9)-_turn(b, par[3])

    def classify(par):
        err = np.linalg.norm(residual(par), axis=1)
        return (err < cut) & (np.linalg.norm(p-par[:3], axis=1) < limit)

    mask = classify(seed)
    for _ in range(4):
        if mask.sum() < min_count:
            return None
        seed = least_squares(lambda x: residual(x)[mask].ravel(), seed,
                             loss="soft_l1", f_scale=cut*.3).x
        updated = classify(seed)
        if np.array_equal(mask, updated):
            break
        mask = updated
    if mask.sum() < min_count or np.min(b[mask] @ b[mask].T) > np.cos(np.radians(min_span_deg)):
        return None
    error = 2*np.arcsin(np.minimum(1., np.linalg.norm(residual(seed), axis=1)/2))
    return Fix(seed[:3], np.arctan2(np.sin(seed[3]), np.cos(seed[3])), mask, error)


def quiet_bias(samples, rate, *, spread_rad_s, min_seconds=5):
    """Robust constant rate bias from quiet, stationary one-second blocks.

    Samples must be uniformly spaced in rad/s. Check for a stationary scene
    independently, since perfectly steady rotation can also have low spread.
    """
    g = np.asarray(samples, dtype=float)
    if g.ndim != 2 or g.shape[1] != 3 or not np.isfinite(g).all():
        raise ValueError("Expected N by 3 finite gyro samples")
    if not isinstance(rate, (int, np.integer)) or rate < 2 or spread_rad_s <= 0 or min_seconds < 1:
        raise ValueError("Invalid rate or quiet-block thresholds")
    blocks = g[:len(g)//rate*rate].reshape(-1, rate, 3)
    quiet = np.linalg.norm(blocks.std(axis=1), axis=1) < spread_rad_s
    if quiet.sum() < min_seconds:
        raise ValueError("Insufficient stationary evidence")
    return np.median(blocks[quiet].mean(axis=1), axis=0), int(quiet.sum())

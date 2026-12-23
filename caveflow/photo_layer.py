"""Robust colour transfer on existing measured samples. Input RGB in 8-bit display space."""
import numpy as np

LUMA = np.array([.299, .587, .114])


def best(ids, scores, n):
    """Row number of highest-scoring observation per point, -1 if absent."""
    index = np.full(n, -1, dtype=int)
    peak = np.full(n, -np.inf)
    np.maximum.at(peak, ids, scores)
    hit = np.flatnonzero(scores == peak[ids])
    np.maximum.at(index, ids[hit], hit)
    return index


def pair_calibration(source, target, holdout):
    """Constrained tone curve and small channel gains from corresponding samples.

    Hold out entire spatial patches. Retain the original if the transfer fails
    to improve the median or makes the 90th percentile substantially worse.
    """
    train = ~holdout
    if train.sum() < 100 or holdout.sum() < 50:
        return dict(active=False, pairs=int(len(source)), held=int(holdout.sum()))
    x = source[train].astype(float)
    y = target[train].astype(float)
    a, b = x @ LUMA, y @ LUMA
    ratio = np.median((y/b[:, None]) / np.maximum(x/a[:, None], .1), axis=0)
    ratio = np.clip(ratio, .87, 1.14)
    # Robustly fit log brightness around mid-grey, bounding contrast and gain.
    u, v = np.log(a/128), np.log(b/128)
    slope = 1.
    for _ in range(6):
        intercept = np.clip(np.median(v-slope*u), -.21, .30)
        wt = 1/(1+((v-intercept-slope*u)/.30)**2)
        slope = np.clip(np.sum(wt*u*(v-intercept))/max(np.sum(wt*u*u), .01), .50, 1.05)
    model = dict(active=True, pairs=int(len(source)), held=int(holdout.sum()),
                 exponent=float(slope), intercept=float(intercept), gains=ratio.tolist())
    def residual(rgb):
        return np.percentile(np.mean(abs(rgb.astype(float)-target[holdout]), axis=1), [50, 90])
    pre = residual(source[holdout])
    post = residual(transfer(source[holdout], model))
    model.update(before=pre.tolist(), trial=post.tolist(),
                 active=bool(post[0] < pre[0] and post[1] <= pre[1]+2))
    return model


def transfer(rgb, model):
    if not model['active']:
        return rgb.astype(float)
    a = rgb @ LUMA
    corrected = rgb * model['gains']
    b = 128 * np.exp(model['intercept']) * (a/128)**model['exponent']
    factor = np.clip(b / np.maximum(corrected @ LUMA, 1.), .67, 3.4)
    return (corrected * factor[:, None]).clip(0, 255)


def consensus(ids, rgb, quality, n):
    """Return per-sample robust RGB, retained rows, weights and dominant row."""
    if np.any(quality <= 0) or np.any(ids < 0) or np.any(ids >= n):
        raise ValueError('Bad sample index or score')
    def average(weight):
        sums = np.bincount(ids, weight, minlength=n)
        return np.column_stack([np.bincount(ids, weight*x, minlength=n)
                                for x in rgb.T]) / np.maximum(sums[:, None], 1e-12)
    weight = quality.astype(float)
    for _ in range(3):
        delta = rgb - average(weight)[ids]
        dy = delta @ LUMA
        chroma = np.max(abs(delta-dy[:, None]), axis=1)
        distance = (dy/42)**2 + (chroma/18)**2
        weight = quality / (1 + distance)
    top = best(ids, weight, n)
    keep = (distance <= 3.3) & (weight >= .09 * weight[top[ids]])
    keep[top[top >= 0]] = True
    weight = weight*keep
    return average(weight), keep, weight, top

"""Search wide and supporting views using the original ray bundle and texture."""
import argparse
from functools import lru_cache
from pathlib import Path
import numpy as np
from .wide_search import unit, project, peak, grid
from .recovery_mesh import read, sha, write
from .refine_evidence import require


def corridor(centre, ends, size, width):
    # Distance of each pixel to the projected depth interval.
    g = grid(size) + centre
    edge = ends[1]-ends[0]
    d = g-ends[0]
    t = np.clip((d @ edge)/max(edge@edge, 1e-9), 0., 1.)
    return np.linalg.norm(d-t[:, :, None]*edge, axis=2) <= width


def offsets(x, c, p, other, dest, normal):
    a = x-c
    if min(abs(unit(a)@normal), abs(unit(x-other)@normal)) < .28:
        return None
    inv = np.linalg.inv(p)
    delta = inv[:, :2] - np.outer(a, normal @ inv[:, :2]) / (normal @ a)
    q = dest @ (x-other)
    jac = (dest[:2] - np.outer(q[:2]/q[2], dest[2])) @ delta
    return jac * ((p @ a)[2] / q[2])


def scores(cv, x, target, sources, normal, half, size, centre):
    j, C, P, image = target
    pattern = cv.getRectSubPix(image, (2*(size+half)+1,)*2, tuple(centre.astype(float)-.5))
    maps = {'A':[], 'B':[]}
    for c, p, uv, src, side in sources:
        jac = offsets(x, C, P, c, p, normal)
        if jac is None:
            continue
        sv = np.linalg.svd(jac, compute_uv=False)
        if sv[0] > 3.8 or sv[-1] < .3 or sv[0] > 2.6*sv[-1]:
            continue
        box = grid(half) @ jac.astype(np.float32).T + (uv-.5).astype(np.float32)
        if (box < 0).any() or (box >= np.array(src.shape[::-1])-1).any():
            continue
        tile = cv.remap(src, box, None, cv.INTER_LINEAR)
        if tile.std() >= 2.:
            maps[side].append(cv.matchTemplate(pattern, tile, cv.TM_CCOEFF_NORMED))
    if not all(maps.values()):
        return None
    return np.stack([np.median(m, axis=0) for m in maps.values()])


def match(cv, x, target, sources, local):
    j, C, P, image = target
    mean = np.mean([s[0] for s in sources], axis=0)
    axis = unit(x-mean)
    bisector = unit(axis+unit(x-C))
    z = project(x,C,P)
    ends = project(x+np.array([-.42,.42])[:,None]*axis,C,P)
    centre = np.floor(z)+.5
    size = int(np.clip(np.max(abs(ends-centre))+8, 14, 68))
    # A sufficiently wide search strip even if the initial depth is wrong.
    gate = corridor(centre, ends, size, 3.)
    step = grid(size)+centre
    gate &= np.all((step >= 16) & (step <= np.array(image.shape[::-1])-16), axis=2)
    if gate.sum() < 40:
        return None
    alternatives = []
    for normal in [bisector, *local]:
        stacks = [scores(cv,x,target,sources,normal,h,size,centre) for h in [9,15]]
        if any(a is None for a in stacks):
            continue
        layers = np.stack(stacks)
        agg = layers.mean((0,1))
        best = peak(np.where(gate,agg,-1.), exclusion=4)
        if best is None:
            continue
        xy, val, gap = best
        col, row = np.rint(xy).astype(int)
        strength = layers[:, :, row, col]
        if val < .61 or gap < .07 or strength.min() < .44:
            continue
        # Both independent source pools must favour this texture locally.
        pair = layers.mean(0)
        if np.max(np.where(gate, pair, -1.).max((1,2))-pair[:,row,col]) > .055:
            continue
        alternatives.append(dict(uv=(xy-size+centre).tolist(), score=float(val),
                                 margin=gap, support=strength.tolist()))
    if not alternatives:
        return None
    alternatives.sort(key=lambda a:-a['score'])
    top = alternatives[0]
    if any(np.linalg.norm(np.subtract(a['uv'],top['uv'])) > 2. and
           a['score'] > top['score']-.04 for a in alternatives[1:]):
        return None
    return top


def run(trial, split, matches, probe, search, out):
    import cv2 as cv
    from scipy.spatial import cKDTree
    require(not out.exists() and all(not out.resolve().is_relative_to(p.resolve()) for p in
            (trial, split, matches, probe, search)), 'Choose fresh local output')
    receipt = read(search/'receipt.json')
    m = read(matches/'match.json')
    q = read(probe/'receipt.json')
    bank = trial/'bank'
    require(receipt['matches'] == sha(matches/'match.json') and receipt['probe'] == sha(probe/'receipt.json')
            and sha(bank/'bank.json') == receipt['source'] and sha(matches/'rays.npz') == m['rays']
            and sha(probe/'probe.npz') == q['outputs']['probe.npz']
            and sha(bank/'inputs.json') == read(bank/'bank.json')['inputs']
            and all(sha(search/n) == h for n,h in receipt['outputs'].items()), 'Changed search inputs')
    data = dict(np.load(matches/'rays.npz'))
    base = dict(np.load(probe/'probe.npz'))
    registry = read(bank/'inputs.json')['photos']
    info = read(search/'search.json')
    cam = dict(np.load(search/'cameras.npz'))
    names = info['names']
    C,P = cam['centre'],cam['projection']
    used = {registry[n] for n in m['names']}
    eligible = []
    for name in names:
        eligible.append(registry[name] not in used)
        used.add(registry[name])
    hashes = {}
    cv.setNumThreads(2)
    @lru_cache(maxsize=108)
    def load(original, j):
        name = m['names'][j] if original else names[j]
        root = split/data['side'][j]/'high/images' if original else bank/'images'
        path = root/name
        require(path.resolve().is_relative_to(root.resolve()), 'Invalid photo path')
        digest = sha(path)
        require(digest == info['photos'].get(name, digest) and
                (original or digest not in m['images'].values()), 'Changed or duplicated photo')
        hashes[name] = digest
        image = cv.imread(str(path),cv.IMREAD_GRAYSCALE)
        require(image is not None, 'Missing photo')
        return image
    results = []
    points = base['B'][base['valid_A'] & base['valid_B']]
    tree = cKDTree(points)
    ids = list(dict.fromkeys(int(i) for row in info['groups'] for i in row['track_ids'].split()))
    for k in ids:
        obs = np.flatnonzero(data['track']==k)
        src = data['image'][obs]
        x = .5*(base['A'][k]+base['B'][k])
        delta = x-C
        uvw = np.einsum('ijk,ik->ij', P, delta)
        uv = uvw[:,:2]/np.maximum(uvw[:,2:],1e-10)
        original = data['centre'][src]
        angle = np.rad2deg(np.arccos(np.clip(unit(delta) @ unit(x-original.mean(0)), -1, 1)))
        field = (np.array(eligible) & (angle >= 5) & (angle <= 50) & (uvw[:,2] > 0)
                 & (np.linalg.norm(delta, axis=1) < 9) & (uv >= 12).all(axis=1))
        near = points[tree.query_ball_point(x, .65)]
        local = []
        if len(near) >= 5:
            eig, basis = np.linalg.eigh(np.cov(near.T))
            if eig[0] < .5*eig[1]:
                local.append(basis[:,0])
        sources = [(data['centre'][i],data['projection'][i],data['uv'][ii],load(True,int(i)),
                    data['side'][i]) for i,ii in zip(src,obs)]
        for j in np.flatnonzero(field):
            image = load(False,int(j))
            if np.any(uv[j] > np.array(image.shape[::-1])-12):
                continue
            result = match(cv,x,(j,C[j],P[j],image),sources,local)
            results.append(dict(track=k,image=int(j),angle=float(angle[j]),match=result))
    out.mkdir(parents=True)
    write(out/'views.json',dict(photos=hashes,results=results))
    write(out/'receipt.json',dict(search=sha(search/'receipt.json'),code=sha(Path(__file__)),
                                  views=sha(out/'views.json'),opencv=cv.__version__))
    print(len(ids), 'tracks', len(results), 'views', sum(bool(v['match']) for v in results), 'candidates')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('trial','split','matches','probe','search','out'):
        p.add_argument(name, type=Path)
    from .storage import parse_paths
    run(**vars(parse_paths(p)))

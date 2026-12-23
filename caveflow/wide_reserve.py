"""Reserve non-track photos from the original split as a separate prediction test."""
import argparse
from functools import lru_cache
from pathlib import Path
import numpy as np
from .wide_search import unit
from .wide_corridor import match
from .recovery_mesh import read, sha, write
from .refine_evidence import require


def run(trial, registered, photos, matches, probe, search, out):
    import cv2 as cv
    import pycolmap
    from scipy.spatial import cKDTree
    require(not out.exists() and all(not out.resolve().is_relative_to(p.resolve()) for p in
            (trial,registered,photos,matches,probe,search)), 'Choose new local output')
    bank = trial/'bank'
    receipt = read(search/'receipt.json')
    m, q = read(matches/'match.json'), read(probe/'receipt.json')
    source = read(bank/'inputs.json')
    require(sha(matches/'match.json') == receipt['matches'] and sha(probe/'receipt.json') == receipt['probe']
            and sha(bank/'bank.json') == receipt['source'] and sha(bank/'inputs.json') == read(bank/'bank.json')['inputs']
            and all(sha(registered/n) == h for n,h in source['model'].items())
            and sha(matches/'rays.npz') == m['rays'] and sha(probe/'probe.npz') == q['outputs']['probe.npz']
            and all(sha(search/n) == h for n,h in receipt['outputs'].items()), 'Changed inputs')
    data = dict(np.load(matches/'rays.npz'))
    base = dict(np.load(probe/'probe.npz'))
    info = read(search/'search.json')
    cam = dict(np.load(search/'cameras.npz'))
    lookup = {name:j for j,name in enumerate(info['names'])}
    ix = np.array([lookup[n] for n in m['names']])
    C,P = cam['centre'][ix],cam['projection'][ix]
    require(np.allclose(C,data['centre'],atol=1e-7,rtol=0), 'Camera positions changed')
    rec = pycolmap.Reconstruction(registered)
    cameras = pycolmap.Reconstruction(bank/'sparse')
    require(all(sha(bank/'sparse'/n) == h for n,h in read(bank/'bank.json')['sparse'].items()),
            'Changed undistorted cameras')
    cv.setNumThreads(2)
    hashes = {}
    @lru_cache(maxsize=14)
    def mapping(camera_id, shape, p):
        cam = rec.cameras[camera_id]
        require(cam.model_name in ('OPENCV','PINHOLE'), 'Expected OPENCV or PINHOLE source photos')
        K = np.array(p).reshape(3,3)
        native = cam.calibration_matrix().copy()
        # COLMAP image coordinates start half a pixel above OpenCV array centres.
        native[:2,2] -= .5
        K[:2,2] -= .5
        return cv.initUndistortRectifyMap(native, np.asarray(cam.params[4:]) if
                cam.model_name == 'OPENCV' else None, None, K, shape, cv.CV_32FC1)
    @lru_cache(maxsize=80)
    def image(i):
        name = m['names'][i]
        im = rec.find_image_with_name(name)
        path = photos/name
        require(path.resolve().is_relative_to(photos.resolve()) and sha(path) == source['photos'][name],
                'Missing or changed source photo')
        hashes[name] = source['photos'][name]
        x = cv.imread(str(path), cv.IMREAD_GRAYSCALE)
        require(x is not None and x.shape == (im.camera.height, im.camera.width), 'Wrong photo dimensions')
        view = cameras.find_image_with_name(name).camera
        K = view.calibration_matrix()
        require(view.model_name == 'PINHOLE' and np.allclose(K @ K.T,P[i] @ P[i].T),
                'Invalid intrinsics')
        return cv.remap(x, *mapping(im.camera_id, (view.width, view.height),
                                     tuple(K.ravel())), cv.INTER_LINEAR)
    points = base['B'][base['valid_A'] & base['valid_B']]
    tree = cKDTree(points)
    results = []
    ids = list(dict.fromkeys(int(i) for row in info['groups'] for i in row['track_ids'].split()))
    for k in ids:
        obs = np.flatnonzero(data['track']==k)
        src = data['image'][obs]
        x = .5*(base['A'][k]+base['B'][k])
        delta = x-C
        uvw = np.einsum('ijk,ik->ij',P,delta)
        uv = uvw[:,:2]/np.maximum(uvw[:,2:],1e-10)
        axis = unit(x-C[src].mean(0))
        angle = np.rad2deg(np.arccos(np.clip(unit(delta)@axis,-1,1)))
        field = (angle >= 5) & (angle <= 50) & (uvw[:,2]>0) & (np.linalg.norm(delta,axis=1)<9)
        field &= (uv >= 16).all(axis=1)
        field[src] = False
        near = points[tree.query_ball_point(x,.65)]
        local = []
        if len(near) >= 5:
            eig,basis = np.linalg.eigh(np.cov(near.T))
            if eig[0] < .5*eig[1]:
                local.append(basis[:,0])
        sources = []
        for i,ii in zip(src,obs):
            ray = np.linalg.solve(data['projection'][i],np.r_[data['uv'][ii],1.])
            qpix = P[i]@ray
            sources.append((C[i],P[i],qpix[:2]/qpix[2],image(int(i)),data['side'][i]))
        for j in np.flatnonzero(field):
            other = image(int(j))
            if np.any(uv[j] > np.array(other.shape[::-1])-16):
                continue
            observation = match(cv,x,(j,C[j],P[j],other),sources,local)
            results.append(dict(track=k,image=int(ix[j]),angle=float(angle[j]),match=observation))
    out.mkdir(parents=True)
    write(out/'views.json',dict(photos=hashes,results=results))
    write(out/'receipt.json',dict(search=sha(search/'receipt.json'),code=sha(Path(__file__)),
          matcher=sha(Path(__file__).with_name('wide_corridor.py')), views=sha(out/'views.json')))
    print(len(results), 'reserve views', sum(bool(v['match']) for v in results),'texture matches')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('trial','registered','photos','matches','probe','search','out'):
        p.add_argument(name, type=Path)
    from .storage import parse_paths
    run(**vars(parse_paths(p, raw="photos")))

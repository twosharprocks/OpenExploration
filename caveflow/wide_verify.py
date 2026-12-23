"""Cross-validate wide-view point estimates. Never move the registered mesh."""
import argparse
import csv
from pathlib import Path

import numpy as np
from .wide_search import project
from .recovery_mesh import read, sha, write
from .refine_evidence import require


def residual(x, views):
    return np.asarray([project(x,c,p)-uv for c,p,uv in views]).reshape(-1,2)


def errors(x, views):
    return np.linalg.norm(residual(x, views), axis=1)


def fit(seed, views):
    from scipy.optimize import least_squares
    require(len(views) >= 2, 'At least two camera views are required')
    opt = least_squares(lambda x: residual(x,views).ravel(), seed, loss='soft_l1', f_scale=1.)
    require(opt.success and np.all(np.isfinite(opt.x)), 'Invalid triangulation')
    return opt.x


def rms(e):
    return float(np.sqrt(np.mean(e**2))) if len(e) else None


def predict(seed, source, extra, test):
    baseline = fit(seed, source)
    revised = fit(seed, source+extra)
    before, after = errors(baseline,test), errors(revised,test)
    loo = [float(errors(fit(seed,source+extra[:i]+extra[i+1:]), [v])[0])
           for i,v in enumerate(extra)]
    return dict(original=baseline.tolist(), proposal=revised.tolist(),
                movement_cm=float(100*np.linalg.norm(revised-baseline)),
                original_max=float(max(errors(revised,source))),
                loo_px=loo, before_px=before.tolist(), after_px=after.tolist(),
                before_rms=rms(before), after_rms=rms(after))


def result(row):
    if min(row['training'], row['reserve']) < 2 or min(row['angle_fit'], row['angle_test']) < 8:
        return 'insufficient_views'
    if row['original_max'] > 2:
        return 'source_conflict'
    if max(row['loo_px']) > 3 or np.quantile(row['loo_px'],.90) > 2:
        return 'unstable_fit'
    if max(row['after_px']) > 2:
        return 'reserve_conflict'
    if (row['after_rms'] >= .95*row['before_rms'] or
            row['before_rms']-row['after_rms'] < .1 or
            np.sum(np.less(row['after_px'],row['before_px'])) <= row['reserve']/2):
        return 'no_clear_gain'
    if row['split_cm'] is None or row['split_cm'] > 4:
        return 'split_conflict'
    return 'supported'


def run(matches, probe, search, corridor, reserve, out):
    require(not out.exists() and all(not out.resolve().is_relative_to(p.resolve()) for p in
            (matches,probe,search,corridor,reserve)), 'Choose fresh output')
    meta = read(matches/'match.json')
    audit = read(probe/'receipt.json')
    rec = read(search/'receipt.json')
    require(sha(matches/'match.json') == rec['matches'] and sha(probe/'receipt.json') == rec['probe']
            and sha(matches/'rays.npz') == meta['rays'] and sha(probe/'probe.npz') == audit['outputs']['probe.npz']
            and all(sha(search/n)==h for n,h in rec['outputs'].items()), 'Source evidence changed')
    for root in [corridor, reserve]:
        r = read(root/'receipt.json')
        require(r['search'] == sha(search/'receipt.json') and r['views'] == sha(root/'views.json'),
                'Changed candidate observations')
    data = dict(np.load(matches/'rays.npz'))
    base = dict(np.load(probe/'probe.npz'))
    info = read(search/'search.json')
    cam = dict(np.load(search/'cameras.npz'))
    def lookup(path):
        groups = {}
        for v in read(path/'views.json')['results']:
            if v['match']:
                groups.setdefault(v['track'],[]).append(v)
        return groups
    training, validation = lookup(corridor), lookup(reserve)
    def view(t):
        i = t['image']
        return cam['centre'][i],cam['projection'][i],np.array(t['match']['uv'])
    track_ids = list(dict.fromkeys(int(i) for r in info['groups'] for i in r['track_ids'].split()))
    tracks = {}
    for k in track_ids:
        src = np.flatnonzero(data['track']==k)
        images = data['image'][src]
        old = [(data['centre'][i],data['projection'][i],data['uv'][j]) for j,i in zip(src,images)]
        origin = {meta['names'][i] for i in images}
        def names(seq):
            return [info['names'][t['image']] for t in seq]
        a, b = training.get(k,[]), validation.get(k,[])
        n1,n2 = names(a), names(b)
        require(len(origin.union(n1,n2)) == len(src)+len(n1)+len(n2), 'Same image used twice')
        seed = (base['A'][k]+base['B'][k])*.5
        row = predict(seed, old, list(map(view,a)), list(map(view,b)))
        # Alternate by decreasing parallax, preserving the original split.
        ordered = sorted(a,key=lambda t:(-t['angle'],t['image']))
        delta = None
        if len(ordered) >= 2:
            points = []
            for offset, side in enumerate('AB'):
                original = [v for v,i in zip(old,images) if data['side'][i]==side]
                points.append(fit(seed,original+list(map(view,ordered[offset::2]))))
            delta = float(100*np.linalg.norm(points[0]-points[1]))
        row.update(track=k, training=len(a), reserve=len(b), fit_names=n1, test_names=n2,
                   angle_fit=max((v['angle'] for v in a),default=0.),
                   angle_test=max((v['angle'] for v in b),default=0.),
                   previous_cm=float(100*np.linalg.norm(base['A'][k]-base['B'][k])),
                   split_cm=delta)
        row['status'] = result(row)
        tracks[k] = row
    reports = []
    for group in info['groups']:
        members = list(map(int,group['track_ids'].split()))
        good = [k for k in members if tracks[k]['status']=='supported']
        reports.append(dict(section=group['section'],unit=group['unit'],group=group['group'],
                            prior_cm=group['offset_cm'],total=len(members),supported=len(good),
                            points=' '.join(map(str,good)),decision='review_surface' if len(good)>=3
                            else 'retain_original'))
    out.mkdir(parents=True)
    def table(name, rows):
        with (out/name).open('w',newline='',encoding='utf-8') as stream:
            writer = csv.DictWriter(stream,fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    table('groups.csv',reports)
    table('tracks.csv',[{key:val for key,val in row.items() if not isinstance(val,list)}
                        for row in tracks.values()])
    write(out/'predictions.json',list(tracks.values()))
    write(out/'supported.json',dict(frame='registered metric', mesh_changed=False,
          estimates=[dict(track=k,xyz=t['proposal']) for k,t in tracks.items() if t['status']=='supported']))
    write(out/'receipt.json',dict(code=sha(Path(__file__)),search=sha(search/'receipt.json'),
          corridor=sha(corridor/'receipt.json'),reserve=sha(reserve/'receipt.json'),
          outputs={name:sha(out/name) for name in ['tracks.csv','groups.csv','predictions.json','supported.json']}))
    print(len(tracks),'tracks analysed', sum(t['status']=='supported' for t in tracks.values()),'supported')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('matches','probe','search','corridor','reserve','out'):
        p.add_argument(name,type=Path)
    from .storage import parse_paths
    run(**vars(parse_paths(p)))

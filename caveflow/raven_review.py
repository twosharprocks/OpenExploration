"""Run a bidirectional audit and produce an isolated local PLY for one Raven restart."""
import argparse
from pathlib import Path
import shutil
import numpy as np
from scipy.spatial import cKDTree

from .raven import decode
from .odometry import track, voxel
from .track_audit import audit
from .__main__ import sha, write


def local_cloud(folder,step):
    chosen=voxel(np.load(folder/'fit.npy',mmap_mode='r'),step)
    other=np.load(folder/'check.npy',mmap_mode='r')
    if not len(other):
        raise ValueError('No independent samples')
    tree=cKDTree(other[:,:3])
    rows=[]
    for j in range(0,len(chosen),100000):
        batch=chosen[j:j+100000]
        d,k=tree.query(batch[:,:3],k=5,distance_upper_bound=step*1.65)
        dt=abs(other[np.minimum(k,len(other)-1),3]-batch[:,3,None])
        rows.append(batch[((d<step*1.65)&(dt>.25)).any(axis=1),:3])
    x=np.vstack(rows)
    if len(x)<40:
        raise ValueError('Too little repeated support')
    return x


def review(bag,output,expected=None,spacing=.055,storage=None):
    if output.exists() or output.resolve().is_relative_to(bag.resolve().parent):
        raise ValueError('Select an unused local directory outside the capture directory')
    if not .01<=spacing<=.5:
        raise ValueError('Display spacing must be 0.01 to 0.5 metres')
    work=output
    cache=output/'decoded'
    if storage:
        run=output.relative_to(storage.output)
        work=storage.write(run,'working')
        cache=storage.write(run/'decoded','cache')
    for dest in (cache,work,output):
        if dest.exists() or dest.resolve().is_relative_to(bag.resolve().parent):
            raise ValueError('Choose fresh local run paths outside the capture directory')
        ancestor=next(q for q in dest.parents if q.exists())
        if shutil.disk_usage(ancestor).free<bag.stat().st_size*5+2**30:
            raise ValueError('Insufficient scratch capacity')
    src=decode(bag,cache,expected)
    f,b,a=work/'forward',work/'reverse',work/'audit'
    track(cache,f)
    track(cache,b,reverse=True,minimum=.42,step=.052)
    stats=audit(cache,f,b,a)
    return finish(src,stats,a,output,spacing,work if storage else None,cache)


def finish(src,stats,a,output,spacing=.055,work=None,cache=None):
    """Share the repeated-return filter with the checkpointed review."""
    if stats['source'] != src['sha256']:
        raise ValueError("Audit belongs to another scan")
    points=local_cloud(a,spacing)
    if work:
        output.mkdir(parents=True)
    ply=output/'local.ply'
    with ply.open('xb') as fp:
        fp.write(('ply\nformat binary_little_endian 1.0\nelement vertex %d\n'
                  'property float x\nproperty float y\nproperty float z\nend_header\n'%len(points)).encode())
        points.astype('<f4').tofile(fp)
    record=dict(source=src['sha256'],local_cloud=sha(ply),count=len(points),spacing=spacing,
                status='unjoined local review',tracking=stats)
    if work:
        record.update(workspace=str(work), decoded=str(cache))
    write(output/'review.json',record)
    return record


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('bag',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--sha256',dest='expected')
    p.add_argument('--spacing',type=float,default=.055)
    from .storage import parse_paths
    args, storage = parse_paths(p, raw="bag", exports="output", with_layout=True)
    print(review(**vars(args), storage=storage))

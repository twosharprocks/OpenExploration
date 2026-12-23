"""Propose a local tie from two review windows. Does not join or edit either scan."""
import argparse
import json
from pathlib import Path
import numpy as np
from .__main__ import write
from .registration import register, voxel, metrics
from .rock_test import verify


def window(folder,seconds):
    a,b=seconds
    if not np.isfinite([a,b]).all() or not 0<=a<b:
        raise ValueError("Expected a non-negative start and a later end in seconds")
    def part(name):
        d=np.load(folder/name,mmap_mode="r")
        if d.ndim!=2 or d.shape[1]!=4:
            raise ValueError("Expected XYZ and sweep time")
        x=d[(d[:,3]>=a)&(d[:,3]<b),:3]
        if len(x)<100 or len(x)>3000000 or not np.isfinite(x).all():
            raise ValueError("Choose a populated local window, up to three million points")
        return voxel(x,.048).astype(float)
    return part('fit.npy'),part('check.npy')


def propose(first,second,output,first_s,second_s):
    if output.exists() or any(output.resolve().is_relative_to(k.resolve()) for k in [first,second]):
        raise ValueError("Select a fresh report outside the scan folders")
    hashes=[json.loads((f/'audit.json').read_bytes())['source'] for f in (first,second)]
    if hashes[0]==hashes[1] and max(first_s[0],second_s[0])<min(first_s[1],second_s[1]):
        raise ValueError("Self-checks must use disjoint time windows")
    x,u=window(first,first_s)
    y,v=window(second,second_s)
    from .registration import hypotheses
    guesses=hypotheses(x,y,.135,3,12,True)
    opts=register(x,y,limit=1,turn=360,extra=guesses)
    proposals=[]
    for score,r,c,condition in opts:
        proposals.append(dict(R=r.tolist(),t=c.tolist(),score=score,conditioning=condition,
                              proximity=metrics(u,v,r,c),support=verify(u,v,r,c)))
    record=dict(sources=hashes,first_s=first_s,second_s=second_s,
                status="review only",direction="first XYZ = R @ second XYZ + t (m)",
                candidates=proposals)
    write(output,record)
    return record


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('first','second','output'):
        p.add_argument(name,type=Path)
    p.add_argument('--first-s',nargs=2,type=float,required=True)
    p.add_argument('--second-s',nargs=2,type=float,required=True)
    from .storage import parse_paths
    print(len(propose(**vars(parse_paths(p, exports="output")))['candidates']),"hypotheses for review")

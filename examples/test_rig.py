"""Derive independent metric targets for examples/photos.py ONLY."""
import csv
import sys
from pathlib import Path
import numpy as np


def centres(path):
    with path.open(encoding="utf8") as f:
        for line in f:
            if line.startswith("#"):
                continue
            fields = line.split()
            w, x, y, z, *t = map(float, fields[1:8])
            rot = np.array([[1-2*y*y-2*z*z, 2*x*y-2*z*w, 2*x*z+2*y*w],
                            [2*x*y+2*z*w, 1-2*x*x-2*z*z, 2*y*z-2*x*w],
                            [2*x*z-2*y*w, 2*y*z+2*x*w, 1-2*x*x-2*y*y]])
            name = fields[-1]
            k = int(name.removeprefix("frame").removesuffix(".png"))
            if name!=f"frame{k:03}.png" or not 0<=k<10:
                raise ValueError("Synthetic photos only")
            yield [name, "check" if k in (1,4,8) else "fit", *(-rot.T @ t),
                   (k-4)*.145, 0., -.12*np.sin(k*.7)]
            next(f)


if __name__=="__main__":
    rows = list(centres(Path(sys.argv[1])))
    if len(rows)!=10:
        raise ValueError("Inspect the reconstruction. Expected ten cameras.")
    with Path(sys.argv[2]).open("x",newline="") as f:
        out = csv.writer(f)
        out.writerow("id role x y z east_m north_m up_m".split())
        out.writerows(rows)

"""Synthetic test camera translates across three depth planes in a local frame."""
from pathlib import Path
import sys
import numpy as np
from PIL import Image


def generate(dest):
    dest.mkdir(parents=True)
    rng=np.random.default_rng(483)
    v,u=np.indices((600,800))
    tiles=[]
    for i in range(3):
        base=rng.integers(10,245,(330,520),dtype='u1')
        tiles.append(np.array(Image.fromarray(base).resize((2080,1320),Image.Resampling.BICUBIC)))
    for k in range(10):
        x,y=(k-4)*.145,.12*np.sin(k*.7)
        photo=np.zeros(u.shape,'u1')
        for i,z in enumerate([6,4.5,3.5]):
            a=(u-400)*z/700+x
            b=(v-300)*z/700+y
            valid=[np.ones(u.shape,bool), b>.7, (a<-.92)&(b<.15)][i]
            photo[valid]=tiles[i][np.rint(b[valid]*180+660).astype(int),np.rint(a[valid]*180+1040).astype(int)]
        Image.fromarray(photo).convert('RGB').save(dest/f'frame{k:03}.png')


if __name__ == "__main__":
    generate(Path(sys.argv[1]))

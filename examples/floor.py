"""Build a synthetic sample with a deliberate oval hole, no field observations."""
from pathlib import Path
import sys
import numpy as np


def generate(folder):
    folder.mkdir(parents=True)
    x,t = np.meshgrid(np.linspace(0,60,181), np.linspace(-1,1,55))
    y = 7*np.sin(x/9) + t*(3 + 6*np.exp(-((x-29)/9)**2) + 0.35*np.cos(1.5*x))
    z = 1.8*np.sin(x/6) - 0.16*x + (2+np.cos(x/3))*t**4 + 0.16*np.sin(4*y+x)
    keep = ((x-29)/4)**2 + (y/3)**2 > 1
    ids = np.full(x.shape,-1)
    ids[keep] = np.arange(keep.sum())
    faces = []
    for j in range(1,len(x)):
        for i in range(1,x.shape[1]):
            a,b,c,d = ids[j-1,i-1],ids[j-1,i],ids[j,i],ids[j,i-1]
            for tri in [(a,b,c),(a,c,d)]:
                if min(tri)>=0:
                    faces.append(tri)
    rng = np.random.default_rng(32)
    tone = (0.83+0.12*np.sin(2*y)+0.10*np.cos(4*x+y)+rng.normal(0,0.045,x.shape))
    colors = np.stack([202-45*t,159-12*t,108+27*t],axis=-1)*tone[:,:,None]
    with (folder/"floor.ply").open("x",encoding="ascii") as f:
        print("ply","format ascii 1.0",f"element vertex {keep.sum()}","property float x",
              "property float y","property float z","property uchar red","property uchar green",
              "property uchar blue",f"element face {len(faces)}",
              "property list uchar int vertex_indices","end_header",sep="\n",file=f)
        for p,col in zip(np.stack([x,y,z],axis=-1)[keep],colors[keep]):
            print(*p,*col.clip(0,255).astype(int),file=f)
        for tri in faces:
            print(3,*tri,file=f)


if __name__=="__main__":
    generate(Path(sys.argv[1]))

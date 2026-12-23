"""Apply known displacements in memory and replay the locked B surface checks."""
import argparse
from pathlib import Path
import shutil
import numpy as np
from .blind_surface import RULES, verify
from .blind_check import classify
from .photo_audit import inputs, cloud
from .refine_evidence import require
from .recovery_mesh import get_mesh, read, write, sha, votes

SIZES=(2,5,10,20,50)
MODES=('east','north','up','normal','tangent','bend','scale')


def material_points(vertices,faces,group,xyz):
    """Reproduce the original face indices and barycentric weights before deformation."""
    order=np.argsort(group,kind='stable')
    chunks=np.split(order,np.cumsum(np.bincount(group))[:-1])
    require(len(chunks)==len(xyz),'Unexpected patch count')
    indices=[]
    weights=[]
    for i,ids in enumerate(chunks):
        tri=vertices[faces[ids]].astype(float)
        area=np.linalg.norm(np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]),axis=1)
        rng=np.random.default_rng(361+i)
        pick=rng.choice(len(ids),len(xyz[i]),p=area/area.sum())
        w=rng.dirichlet([1.,1.,1.],len(pick))
        require(np.allclose((tri[pick]*w[:,:,None]).sum(1),xyz[i],rtol=0,atol=1e-9),
                'Cannot reproduce frozen samples')
        indices.append(faces[ids[pick]])
        weights.append(w)
    return np.asarray(indices),np.asarray(weights)


def local_axes(normals):
    # A rigid displacement per patch, using the dominant unoriented normal.
    _,basis=np.linalg.eigh(normals.transpose(0,2,1)@normals)
    normal=basis[:,:,-1].copy()
    ref=np.eye(3)[np.argmin(abs(normal),axis=1)]
    tangent=np.cross(normal,ref)
    tangent/=np.linalg.norm(tangent,axis=1)[:,None]
    return normal,tangent


def field(vertices,mode):
    """Unit peak displacement and scale radius for one section."""
    x=np.asarray(vertices,float)
    y=x-x.mean(0)
    radius=float(np.linalg.norm(y,axis=1).max())
    require(radius>.5,'Section too small for the prescribed 50 cm test')
    if mode=='scale':
        return y/radius,radius
    require(mode=='bend','Expected bend or scale')
    # Smooth bow along the longest axis. Transverse shear keeps the ends fixed.
    basis=np.linalg.eigh(y.T@y)[1]
    axis=y@basis[:,-1]
    t=(axis-axis.min())/np.ptp(axis)
    bow=np.sin(np.pi*t)**2
    require(bow.max()>1e-6,'Degenerate bend field')
    return (bow/bow.max())[:,None]*basis[:,0],radius


def deformation(vertices,faces,z,indices,weights,mode):
    x,n=z['xyz'],z['normals']
    if mode in ('east','north','up'):
        return np.broadcast_to(np.eye(3)[MODES.index(mode)],x.shape),None,{}
    if mode in ('normal','tangent'):
        direction=local_axes(n)[int(mode=='tangent')]
        return np.broadcast_to(direction[:,None,:],x.shape),None,{}
    delta=np.empty_like(x)
    triangle_delta=np.empty((*x.shape[:2],3,3))
    radius={}
    for section in np.unique(z['sections']):
        mask=z['sections']==section
        used=np.unique(faces[mask[z['group']]])
        shifts,r=field(vertices[used],mode)
        radius[str(section)]=r
        lookup=np.zeros_like(vertices,dtype=float)
        lookup[used]=shifts
        dt=lookup[indices[mask]]
        triangle_delta[mask]=dt
        delta[mask]=(dt*weights[mask,:,:,None]).sum(2)
    return delta,triangle_delta if mode=='bend' else None,radius


def displaced_normals(tri,change,distance):
    t=tri+distance*change
    n=np.cross(t[:,:,1]-t[:,:,0],t[:,:,2]-t[:,:,0])
    length=np.linalg.norm(n,axis=2)
    require(np.all(length>0),'Collapsed test triangle')
    return n/length[:,:,None]


def score(x,n,tree,points,bank,frame):
    """Same decisions as blind_check. Skip depth IO only for decisive shape holds."""
    d,idx=tree.query(x,workers=4)
    tests=np.stack([d]+[tree.query(x+sign*RULES['shift_m']*n,workers=4)[0] for sign in (1,-1)])
    support=np.array([len(np.unique(np.floor(points[i[q<=RULES['median_m']]]/RULES['cell_m']),axis=0))
                      for i,q in zip(idx,d)])
    hit=np.zeros(d.shape,np.int32)
    veto=np.zeros_like(hit)
    passed=classify(tests,hit,veto,support)[3]
    need=passed[0]&~passed[1:].any(0)
    if need.any():
        h,v,_=votes(x[need].reshape(-1,3),bank,frame,tolerance=RULES['depth_tolerance_m'])
        hit[need]=h.reshape(-1,d.shape[1])
        veto[need]=v.reshape(-1,d.shape[1])
    status,med,p90,_,conflict=classify(tests,hit,veto,support)
    return dict(status=status,median=med,p90=p90,conflict=np.where(need,conflict,np.nan),
                support=support,depth_checked=need)


def run(trial,split,locked,check,out,reserve=50.):
    from scipy.spatial import cKDTree
    require(not out.exists() and all(not out.resolve().is_relative_to(p.resolve())
            for p in (trial,split,locked,check)) and reserve>=0 and
            shutil.disk_usage(next(p for p in out.resolve().parents if p.exists())).free/2**30>reserve+2,
            'Choose fresh local output and check disk reserve')
    lock=verify(split,locked)
    audit=read(check/'audit.json')
    require(audit['lock']==sha(locked/'lock.json') and audit['holdout']==sha(split/'B/result.json')
        and audit['rules']==RULES and sha(check/'results.npz')==audit['outputs']['results.npz'],
        'Wrong holdout or changed test')
    if lock['prospective']:
        require(read(split/'release_B.json')['lock']==audit['lock'],'Holdout was not bound to this mesh')
    selection=inputs(trial,split)
    z=dict(np.load(locked/'test.npz',allow_pickle=False))
    v,_,f=get_mesh(locked/'surface.ply')
    indices,weights=material_points(v,f,z['group'],z['xyz'])
    tri=v[indices].astype(float)
    points=cloud(split/'B/fused.ply',selection['frame'])['xyz']
    tree=cKDTree(points)
    def evaluate(x,n):
        return score(x,n,tree,points,split/'B/high',selection['frame'])
    baseline=evaluate(z['xyz'],z['normals'])
    with np.load(check/'results.npz') as old:
        for k in ('status','median','p90','support'):
            require(np.array_equal(baseline[k],old[k]),'Unchanged control did not replay: '+k)
    out.mkdir(parents=True)
    protocol=dict(audit=sha(check/'audit.json'),code=sha(Path(__file__)),rules=RULES,
                  prospective=lock['prospective'],sizes_cm=SIZES,modes=MODES,signs=[-1,1],
                  lock=audit['lock'],B=audit['holdout'],selection=sha(split/'selection.json'))
    write(out/'protocol.json',protocol)
    np.savez_compressed(out/'control.npz',**baseline,section=z['sections'],area=z['area'])
    print('Reproduced all',len(z['area']),'original decisions',flush=True)
    radii={}
    for mode in MODES:
        delta,change,radii=deformation(v,f,z,indices,weights,mode)
        speed=np.linalg.norm(delta,axis=-1)
        normal_speed=np.abs(np.sum(delta*z['normals'],axis=-1))
        rows=[]
        for size in SIZES:
            for sign in (-1,1):
                distance=sign*size/100
                n=z['normals'] if change is None else displaced_normals(tri,change,distance)
                result=evaluate(z['xyz']+delta*distance,n)
                rows.append(dict(**result,signed_cm=sign*size,
                    shift_cm=np.median(speed,axis=1)*size,
                    normal_cm=np.median(normal_speed,axis=1)*size))
        np.savez_compressed(out/(mode+'.npz'),**{k:np.stack([row[k] for row in rows]) for k in rows[0]})
        print(mode,'complete',flush=True)
    require(verify(split,locked)==lock and sha(split/'B/fused.ply')==read(split/'B/result.json')['fused']
            and sha(check/'audit.json')==protocol['audit'],'Inputs changed')
    write(out/'receipt.json',dict(radius_m=radii,files={p.name:sha(p) for p in out.iterdir()}))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('trial','split','locked','check','out'):
        p.add_argument(k,type=Path)
    p.add_argument('--reserve-gib',type=float,default=50.)
    from .storage import parse_paths
    a=parse_paths(p)
    run(a.trial,a.split,a.locked,a.check,a.out,a.reserve_gib)

"""Match one rigidly mounted camera recording to a scanner using angular velocities."""
import argparse
import csv
import json
from pathlib import Path
import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.optimize import minimize_scalar
from scipy.signal import correlate,correlation_lags
from .__main__ import write


def sample(t,g,u):
    return np.stack([np.interp(u,t,x) for x in g.T],axis=-1)


def filtered(t,g):
    dt=np.diff(t)
    if (len(t)<100 or g.shape!=(len(t),3) or not np.isfinite(t).all() or
        not np.isfinite(g).all() or np.any(dt<=0) or dt.max()>.05):
        raise ValueError('Need continuous finite timestamps in seconds and gyro XYZ in radians/s')
    return gaussian_filter1d(g,.018/np.median(dt),axis=0)


def coarse(xt,x,rt,r,min_overlap):
    # Signed lag is scanner time minus camera time. Only compare the shared interval.
    def speed(t,g):
        return np.linalg.norm(sample(t,g,np.arange(t[0],t[-1],.02)),axis=1)
    a,b=speed(rt,r),speed(xt,x)
    na,nb=np.ones_like(a),np.ones_like(b)
    lag=correlation_lags(len(a),len(b))*.02+rt[0]-xt[0]
    n=np.rint(correlate(na,nb,method='fft'))
    keep=n>=min_overlap*50
    if not keep.any():
        raise ValueError("Insufficient common recording duration")
    def corr(u,v):
        return correlate(u,v,method='fft')[keep]
    n=n[keep]
    lag=lag[keep]
    s,t=corr(a,nb),corr(na,b)
    u=corr(a*a,nb)-s*s/n
    v=corr(na,b*b)-t*t/n
    score=(corr(a,b)-s*t/n)/np.sqrt(np.maximum(1e-14,u*v))
    score[np.minimum(u,v)<.001*n]=-1
    best=np.argmax(score)
    other=score[abs(lag-lag[best])>1.]
    second=other.max(initial=-1)
    if score[best]<.72 or score[best]-second<.06:
        raise ValueError('Weak or ambiguous motion match')
    return lag[best],score[best],second


def axes(x,y):
    u,sv,v=np.linalg.svd(x.T@y)
    if sv[1]<sv[0]*.01 or sv[0]<1e-6:
        raise ValueError('Need movement about multiple axes')
    return (u*np.array([1,1,np.linalg.det(u@v)]))@v


def align(xt,xg,rt,rg,window=24.,min_overlap=60.):
    if window<4 or min_overlap<window*2:
        raise ValueError("Require at least two motion windows")
    x=filtered(xt,xg)
    r=filtered(rt,rg)
    base,score,rival=coarse(xt,x,rt,r,min_overlap)
    lo=max(xt[0],rt[0]-base)+.18
    hi=min(xt[-1],rt[-1]-base)-.18
    tt=np.arange(lo,hi,.01)
    u=sample(xt,x,tt)
    v=sample(rt,r,tt+base)
    train=(np.floor((tt-lo)/window).astype(int)%2)==0
    m=axes(u[train]-u[train].mean(0),v[train]-v[train].mean(0))
    def windows(m):
        rows=[]
        for i,left in enumerate(np.arange(lo,hi-4,window)):
            sel=(tt>=left)&(tt<left+window)
            a=u[sel]@m
            a-=a.mean(0)
            if np.mean(a*a)<.0008:
                continue
            def loss(lag):
                b=sample(rt,r,tt[sel]+lag)
                return np.mean((a-(b-b.mean(0)))**2)
            opt=minimize_scalar(loss,method='bounded',bounds=(base-.085,base+.085))
            rows.append(dict(camera_s=float(tt[sel].mean()),lag_s=float(opt.x),
                             agreement=float(1-opt.fun/np.mean(a*a)),fit=bool(i%2==0)))
        return rows
    for iteration in range(2):
        rows=windows(m)
        good=[(w['camera_s'],w['lag_s']) for w in rows if w['fit'] and w['agreement']>.8]
        if len(good)<2:raise ValueError('Not enough consistent windows')
        t,y=np.array(good).T
        slope,lag=np.polyfit(t,y,1)
        if abs(slope)>.001:raise ValueError("Excessive apparent time drift")
        v=sample(rt,r,tt*(1+slope)+lag)
        m=axes(u[train]-u[train].mean(0),v[train]-v[train].mean(0))
    pred=u@m
    bias=np.median(v[train]-pred[train],axis=0)
    hold=~train
    residual=np.linalg.norm(v[hold]-pred[hold]-bias,axis=1)
    check=[abs(w['lag_s']-lag-slope*w['camera_s']) for w in rows if not w['fit'] and w['agreement']>.8]
    quality=1-np.sum(residual**2)/max(1e-12,np.sum((v[hold]-v[hold].mean(0))**2))
    if not check or np.median(check)>.012 or quality<.85:
        raise ValueError("Held windows disagree. Check for a detached camera or changing mount")
    return dict(offset_s=float(lag),rate=float(1+slope),axis_matrix=m.tolist(),
                gyro_difference_rad_s=bias.tolist(),coarse_correlation=float(score),
                competing_peak=float(rival),held_explained=float(quality),
                held_error_s=np.percentile(check,[50,95,100]).tolist(),
                held_speed_error_rad_s=np.percentile(residual,[50,95]).tolist(),windows=rows,
                equation="scanner seconds = offset_s + rate * camera sensor seconds",
                axes="camera row gyro @ axis_matrix + gyro_difference_rad_s predicts scanner row gyro")


def frame_map(clock, exposure, frames, fps, scanner_times):
    """Constant frame rate only. Preserve out-of-scan frames and flag them explicitly."""
    if frames<2 or not np.isfinite(fps) or fps<=0:
        raise ValueError('Need a video frame count and positive constant FPS')
    if exposure.ndim!=1 or not np.isfinite(exposure).all() or np.any(np.diff(exposure)<=0):
        raise ValueError('Invalid exposure timeline')
    origin=int(np.argmin(abs(exposure)))
    stamp=exposure[origin:origin+frames]
    if len(stamp)!=frames or abs(stamp[0])>.2/fps or np.max(abs(np.diff(stamp)*fps-1))>.05:
        raise ValueError('Missing exposures or wrong frame rate. Check decoded frame timestamps')
    if len(scanner_times)<2 or np.any(np.diff(scanner_times)<=0) or not np.all(np.isfinite(scanner_times)):
        raise ValueError('Invalid scan times')
    sec=clock['offset_s']+clock['rate']*stamp
    pts=np.arange(frames)/fps
    covered=(sec>=scanner_times[0])&(sec<=scanner_times[-1])
    idx=np.searchsorted(scanner_times,sec).clip(1,len(scanner_times)-1)
    idx-=(sec-scanner_times[idx-1])<(scanner_times[idx]-sec)
    idx[~covered]=-1
    return pts,stamp,sec,idx


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('timing',type=Path)
    p.add_argument('camera',type=Path)
    p.add_argument('report',type=Path)
    p.add_argument('--window',type=float,default=24.)
    p.add_argument('--min-overlap',type=float,default=60.)
    p.add_argument('--frames',type=int)
    p.add_argument('--fps',type=float)
    p.add_argument('--frame-times',type=Path,help="Optional new CSV. Also supply --frames and --fps")
    from .storage import parse_paths
    opt=parse_paths(p, cached="timing", raw="camera", exports="report frame_times")
    if opt.report.exists() or (opt.frame_times and (opt.frame_times.exists() or opt.frame_times.resolve()==opt.report.resolve())):
        raise ValueError("Choose unused output paths")
    if opt.camera.suffix.lower()=='.npz':
        a=np.load(opt.camera)
    else:
        from .insv_imu import telemetry
        a=telemetry(opt.camera)
    b=np.load(opt.timing)
    t=(b['imu'][:,1]-b['sweeps'][0,1])*1e-9
    rec=align(a['t'],a['gyro'],t,b['motion'][:,:3],opt.window,opt.min_overlap)
    rec.update(scanner=opt.timing.name,camera=opt.camera.name)
    if 'frame' in a:
        frame=a['frame']
        z=int(np.argmin(abs(frame)))
        if z<len(frame)-1:
            rec['exposure_period_s']=float(np.median(np.diff(frame[z:])))
            rec['exposure_zero_s']=float(frame[z])
    if any(v is not None for v in (opt.frame_times,opt.fps,opt.frames)):
        if 'frame' not in a or any(v is None for v in (opt.frame_times,opt.fps,opt.frames)):
            p.error('Frame mapping needs exposures, --frames, --fps and --frame-times')
        sweep=(b['sweeps'][:,1]-b['sweeps'][0,1])*1e-9+.05
        pts,stamp,sec,idx=frame_map(rec,a['frame'],opt.frames,opt.fps,sweep)
        rate,offset=np.polyfit(pts,sec,1)
        rec['playback']=dict(fps=opt.fps,frames=opt.frames,covered=int((idx>=0).sum()),
                             rate=float(rate),offset_s=float(offset),
                             max_linear_error_s=float(np.max(abs(sec-rate*pts-offset))))
        with opt.frame_times.open('x',newline='',encoding='utf8') as fp:
            writer=csv.writer(fp)
            writer.writerow(['frame','playback_s','sensor_s','scanner_s','nearest_sweep_or_minus_one'])
            for j in range(len(sec)):
                writer.writerow([j,round(pts[j],8),round(stamp[j],8),round(sec[j],8),idx[j]])
    write(opt.report,rec)
    print(json.dumps({k:v for k,v in rec.items() if k!='windows'}))


if __name__=='__main__':
    main()

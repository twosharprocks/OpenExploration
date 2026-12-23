"""Offline diagnostic view of the A controls tested against the second reconstruction."""
import argparse
import json
from pathlib import Path
import numpy as np
from .recovery_mesh import read,sha
from .refine_evidence import require


def export(audit,controls,out):
    r=read(audit/'audit.json')
    require(sha(controls/'frozen.json')==r['held_out']['frozen'] and
            sha(controls/'samples.npz')==read(controls/'frozen.json')['samples'] and
            sha(audit/'holdout.npz')==r['evidence']['holdout.npz'],'Changed control set')
    a=np.load(controls/'samples.npz')
    d=np.load(audit/'holdout.npz')
    names=sorted(r['sections'])
    require(all(k.isalnum() for k in names) and np.array_equal(a['labels'],d['labels']),'Bad labels')
    dist=d['dist']
    flag=np.where(dist[0]>.10,2,np.where(dist[1:].min(0)<=.10,1,0))
    section=np.searchsorted(names,a['labels'])
    rows=np.column_stack([np.rint(a['x']*100),section,flag]).astype(int)
    summary=[[k,r['sections'][k]['camera_error_m'].get('p90'),
              r['patches'].get(k,{}).get('shape',{}).get('within_10cm')] for k in names]
    with out.open('x',encoding='utf8') as fd:
        fd.write(PAGE.replace('@@DATA@@',json.dumps([summary,rows.tolist()],separators=(',',':'),allow_nan=False)))


PAGE="""<!doctype html><html lang=en><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>CaveFlow · Photographic repeatability</title>
<style>
*{box-sizing:border-box}body{margin:auto;max-width:1320px;padding:2.6vw;background:#07151e;color:#edf3f2;font:15px/1.5 system-ui}
h1{margin:4px 0;font-size:clamp(24px,3vw,36px);letter-spacing:-.035em}p{margin:.4em 0 1em;color:#b8cbd1}header{color:#75d9cc;font-weight:700;letter-spacing:.13em;font-size:12px}
main{display:grid;grid-template-columns:minmax(0,1fr) 344px;gap:22px}canvas{width:100%;height:clamp(360px,56vh,690px);display:block}
button,select{font:inherit;color:inherit;background:#16303c;border:1px solid #355363;padding:5px 10px;border-radius:5px;cursor:pointer}
section,aside{background:#0b202b;border:1px solid #233d47;border-radius:10px;padding:14px}
nav,footer{display:flex;gap:10px;align-items:center;flex-wrap:wrap}nav b{margin-right:auto}
footer{font-size:13px;padding:8px 0}i{display:inline-block;width:9px;height:9px;border-radius:100%;margin-right:5px}
table{border-collapse:collapse;width:100%;font-size:14px;font-variant-numeric:tabular-nums}
td,th{text-align:right;padding:5px 2px;border-bottom:1px solid #223e49}th{color:#abc3c9;font-size:12px}td:first-child,th:first-child{text-align:left}
td button{padding:0;background:none;border:0;color:#9ce0dc}tr.on{background:#214451}
small{display:block;font-size:12px;color:#abc3c9;margin-top:12px}
@media(max-width:850px){main{grid-template-columns:1fr}body{padding:14px}}
</style><header>OPENEXPLORATION &nbsp; / &nbsp; CAVEFLOW</header>
<h1>Photographic repeatability</h1>
<p>Each dot is a measured position from set A. Colour shows whether new stereo from set B came within 10 cm.</p>
<main><section><nav><b id=label>All sections</b><button id=reset>Show all</button>
<select id=projection aria-label="Projection"><option>Plan · north up</option><option>Elevation · west to east</option></select></nav>
<canvas id=map aria-label="Rock controls by repeatability"></canvas><footer id=legend></footer>
<p id=note></p><small>Shared registration. The shifted checks move the sample 15 cm each way along the surface normal. Missing matches can reflect limited visibility. This is a diagnostic view, unsuitable for navigation.</small></section>
<aside><table><thead><tr><th>Section</th><th>Repeat</th><th>Track P90</th><th>Patch</th></tr></thead><tbody id=list></tbody></table>
<small>Select a section to inspect it. Repeat includes all matches within 10 cm. Track P90 is the 90th percentile separation of separately triangulated features. Patch is the fraction of candidate surface samples within 10 cm of both clouds.</small></aside></main>
<script>
const [groups,points]=@@DATA@@, by=id=>document.getElementById(id);
const cols=['#58dac7','#ebbb63','#af8bbb'],desc=['Distinct match','Shift also matched','No close match'];
const pct=x=>(100*x).toFixed(1)+'%',sets=groups.map((_,i)=>points.filter(p=>p[3]===i));
let current=-1;
function draw(){
 const all=current<0, data=all?points:sets[current],axis=by('projection').selectedIndex+1;
 by('label').textContent=all?'All sections':groups[current][0];
 document.querySelectorAll('tbody tr').forEach((t,i)=>t.classList.toggle('on',i===current));
 const c=by('map'),ctx=c.getContext('2d'),W=c.clientWidth,H=c.clientHeight;
 c.width=W*2;c.height=H*2;ctx.scale(2,2);
 if(!data.length){by('note').textContent='No fixed samples here.';by('legend').innerHTML='';return}
 let x=Infinity,y=Infinity,X=-Infinity,Y=-Infinity;
 for(const p of data){x=Math.min(x,p[0]);X=Math.max(X,p[0]);y=Math.min(y,p[axis]);Y=Math.max(Y,p[axis])}
 const scale=Math.min((W-44)/Math.max(1,X-x),(H-64)/Math.max(1,Y-y));
 const u=a=>W/2+(a-(x+X)/2)*scale,v=a=>H/2-8-(a-(y+Y)/2)*scale;
 const counts=[0,0,0],size=all?1.8:3;
 for(const p of data){counts[p[4]]++;ctx.fillStyle=cols[p[4]];ctx.fillRect(u(p[0])-size/2,v(p[axis])-size/2,size,size)}
 let step=[1000,500,200,100,50,20,10,5,1].find(q=>q*scale<W*.25)||1;
 ctx.fillStyle='#c9dbdf';ctx.fillRect(10,H-16,step*scale,2);ctx.font='12px system-ui';ctx.fillText(step/100+' m',17+step*scale,H-11);
 by('legend').innerHTML=counts.map((q,i)=>'<span><i style="background:'+cols[i]+'"></i>'+desc[i]+' '+pct(q/data.length)+'</span>').join('');
 by('note').textContent=(data.length-counts[2]).toLocaleString('en')+' of '+data.length.toLocaleString('en')+' controls repeated within 10 cm.';
}
groups.forEach(([name,error,patch],i)=>{
 const row=by('list').insertRow(),data=sets[i];row.innerHTML='<td><button>'+name+'</button></td><td>'+(data.length?pct(data.filter(p=>p[4]!==2).length/data.length):'—')+'</td><td>'+(error===null?'—':(100*error).toFixed(1)+' cm')+'</td><td>'+(patch===null?'—':pct(patch))+'</td>';
 row.querySelector('button').onclick=()=>{current=i;draw()}
});
by('reset').onclick=()=>{current=-1;draw()};by('projection').onchange=draw;window.onresize=draw;draw();
</script></html>"""


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('audit','controls','out'):
        p.add_argument(name,type=Path)
    from .storage import parse_paths
    args=parse_paths(p)
    export(args.audit,args.controls,args.out)

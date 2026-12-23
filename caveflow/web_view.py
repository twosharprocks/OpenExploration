"""One offline HTML file with local geometry, never a dump of a project or scene."""
from base64 import b64encode
from html import escape
import json
from pathlib import Path
import numpy as np

from . import preview


def _blob(a, dtype):
    return b64encode(np.ascontiguousarray(a,dtype=dtype).tobytes()).decode("ascii")


def _indices(values,n,width):
    if values is None:
        return ""
    a=np.asarray(values)
    if (a.ndim!=2 or a.shape[1]!=width or not a.size or a.dtype.kind not in "ui"
            or a.size>6_000_000 or a.min()<0 or a.max()>=n):
        raise ValueError("Invalid geometry indices or too many elements")
    return _blob(a,"<u4")


def data(scene,overlay=None):
    """An explicit allowlist excludes station labels, source metadata and absolute origin."""
    scene.validate()
    p=scene.xyz.astype(float)
    if len(p)>3_000_000:
        raise ValueError("Choose a smaller tile for this viewer")
    lo,hi=p.min(0),p.max(0)
    centre=lo+(hi-lo)*.5
    if not 0<np.linalg.norm(hi-lo)<1e10:
        raise ValueError("Choose geometry with a usable extent")
    colors=scene.rgb
    if colors is None:
        colors=np.tile([158,199,199],(len(p),1))
    if colors.shape!=p.shape or not np.isfinite(colors).all():
        raise ValueError("Check vertex colours")
    d=dict(points=_blob(p-centre,"<f4"),rgb=_blob(colors.clip(0,255),"u1"),
           faces=_indices(scene.faces,len(p),3),lines=_indices(scene.lines,len(p),2),
           span=(hi-lo).tolist(),unit="m" if scene.units=="m" else "units",stations="")
    if overlay is not None:
        overlay.validate()
        if (overlay.lines is None or d["lines"] or overlay.units!=scene.units
                or len(overlay.xyz)>50000 or np.any(overlay.xyz<lo) or np.any(overlay.xyz>hi)):
            raise ValueError("Expected a survey inside the same verified model frame")
        d.update(stations=_blob(overlay.xyz-centre,"<f4"),lines=_indices(overlay.lines,len(overlay.xyz),2))
    return d


def export(scene,target,title="Cave model",overlay=None):
    target=Path(target)
    if target.suffix.lower()!=".html":
        raise ValueError("Choose a new .html file")
    if not title.strip() or len(title)>100 or not title.isprintable():
        raise ValueError("Use a short, printable title")
    payload=json.dumps(data(scene,overlay),allow_nan=False,separators=(",",":"))
    # Substitute the title last. User text never becomes script or an attribute.
    html=PAGE.replace("@DATA@",payload).replace("@TITLE@",escape(title.strip()))
    with target.open("x",encoding="utf8",newline="\n") as f:
        f.write(html)
    return target


PAGE=r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'none'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>@TITLE@ · CaveFlow</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#08151e;color:#ecf5f5;font:14px system-ui,sans-serif;display:flex;flex-direction:column;height:100vh;height:100dvh;overflow:hidden}
header,footer,nav,.row{display:flex;align-items:center;gap:10px}header,footer{justify-content:space-between;padding:16px 24px;background:#0e222e}
header{border-bottom:1px solid #27414d}h1{font-size:clamp(17px,2vw,24px);margin:3px 0 0;line-height:1.2;overflow-wrap:anywhere}
small{font-weight:650;font-size:10px;letter-spacing:.18em;color:#7fe1ca}
button,select{border:1px solid #38535e;background:#152e3b;color:#e3f0f2;font:600 13px system-ui;border-radius:7px;min-height:36px;padding:7px 13px;cursor:pointer}
button:hover,select:hover{background:#23404c}button[aria-pressed=true]{background:#91edd4;color:#082b32;border-color:transparent}
:focus-visible{outline:2px solid #ffc66a;outline-offset:2px}main{position:relative;flex:1;min-height:0;background:radial-gradient(ellipse at 50% 47%,#143140,transparent 74%),#07141e}
canvas{width:100%;height:100%;display:block;cursor:grab;touch-action:none;outline-offset:-3px}canvas:active{cursor:grabbing}
#meta,#scale,#compass,#legend,#help{position:absolute;pointer-events:none;filter:drop-shadow(0 1px 2px #000);font-size:12px;font-weight:550}
#meta{top:16px;left:22px;color:#b6d3dc}#scale{bottom:18px;left:22px}#ruler{border:solid #e3f3f6;border-width:0 1px 2px;height:6px;margin-top:5px}
#compass{right:25px;top:16px;display:grid;justify-items:center;color:#91edd4}#axis{font-size:23px}#legend{bottom:18px;right:24px;text-align:right}
#ramp{height:6px;margin-bottom:6px;border-radius:4px;background:linear-gradient(90deg,#356bbc,#49d7c0,#f9cd75);width:154px}
#help{bottom:18px;left:50%;transform:translateX(-50%);color:#bad0d9;white-space:nowrap}
footer{border-top:1px solid #27414d;flex-wrap:wrap;color:#bad0d9;font-size:12px}nav,.row{gap:6px}input{accent-color:#7fe1ca;max-width:115px}
#msg{margin:0;padding:12px;color:#ffc66a}[hidden]{display:none!important}
@media(max-width:800px){header,footer{padding:10px 12px}header{flex-wrap:wrap}#help,.fine{display:none}button,select{padding:6px 9px}#meta{font-size:10px;left:12px}#legend{right:12px}#ramp{width:115px}#scale{left:12px}input{width:80px}}
</style></head>
<body><header><div><small>OPENEXPLORATION &nbsp; / &nbsp; CAVEFLOW</small><h1>@TITLE@</h1></div>
<nav aria-label="View"><button id="orbit" aria-pressed="true">Orbit</button><button id="plan">Plan</button><button id="side">Side</button><button id="fit">Fit</button></nav></header>
<main><canvas id="view" tabindex="0" aria-label="3D model. Arrow keys rotate, plus and minus zoom, Home resets."></canvas>
<div id="meta"></div><div id="compass"><span id="axis">↑</span>+Y</div>
<div id="scale"><span id="distance"></span><div id="ruler"></div></div>
<div id="help">Drag to orbit &nbsp; · &nbsp; Shift-drag to pan &nbsp; · &nbsp; Scroll to zoom</div>
<div id="legend" hidden><div id="ramp"></div><span id="height"></span></div></main>
<p id="msg" hidden></p>
<footer><div class="row"><select id="colour" aria-label="Colour"><option>Original colour</option><option>Elevation</option></select>
<button id="points">Points</button><button id="survey" aria-pressed="true">Survey</button></div>
<label class="row">Cutaway <input type="range" id="cut" min="0" max="95" value="0"><output id="percent">0%</output></label>
<div class="row"><button id="minus" aria-label="Zoom out">−</button><button id="plus" aria-label="Zoom in">+</button><button id="reset">Reset</button></div>
<span>For reference only · Not for navigation</span></footer>
<script>
"use strict";
const d=@DATA@;
const $=id=>document.getElementById(id);
function unpack(data,T){const a=atob(data),u=new Uint8Array(a.length);for(let i=0;i<u.length;i++)u[i]=a.charCodeAt(i);return new T(u.buffer)}
const P=unpack(d.points,Float32Array),C=unpack(d.rgb,Uint8Array),F=unpack(d.faces,Uint32Array),L=unpack(d.lines,Uint32Array),S=d.stations?unpack(d.stations,Float32Array):P;
const count=P.length/3, mesh=F.length>0, wire=L.length>0&&!mesh&&!d.stations, rad=Math.PI/180;
let canvas=$('view'),gl=canvas.getContext('webgl2',{antialias:true,alpha:true}),screen,paintGPU;
let yaw=-18,pitch=40,zoom=1,dx=0,dy=0,asPoints=false,lines=true,scheduled=false,mode='orbit';

$('points').hidden=!mesh;$('survey').hidden=!L.length||wire;
$('meta').textContent=count.toLocaleString()+' vertices'+(mesh?'  ·  '+(F.length/3).toLocaleString()+' triangles':'')+(L.length?'  ·  '+(L.length/2)+' legs':'')+'  ·  '+(d.unit==='m'?'metres':'unscaled');
$('height').textContent='Low to high   ·   '+Number(d.span[2].toPrecision(4))+' '+d.unit;
function gpu(){
const program=gl.createProgram();
function shader(type,src){let s=gl.createShader(type);gl.shaderSource(s,src);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(s));gl.attachShader(program,s)}
shader(gl.VERTEX_SHADER, '#version 300 es\n'+
'layout(location=0) in vec3 pos;layout(location=1) in vec3 col;uniform mat3 basis;uniform vec3 factor;uniform vec2 pan;uniform float pointSize;uniform float span;uniform bool height;out vec3 rgb;out vec3 q;'+
'void main(){q=basis*pos;gl_Position=vec4(q*factor+vec3(pan,0.),1.);gl_PointSize=pointSize;float t=clamp(pos.z/span+.5,0.,1.);rgb=height?mix(mix(vec3(.21,.42,.74),vec3(.29,.84,.75),min(1.,t*2.)),vec3(.98,.8,.46),max(0.,2.*t-1.)):col;}');
shader(gl.FRAGMENT_SHADER,'#version 300 es\nprecision highp float;in vec3 rgb;in vec3 q;uniform float limit;uniform int kind;out vec4 color;'+
'void main(){vec3 n=cross(dFdx(q),dFdy(q));if(q.z>limit)discard;float light=kind==1?.64+.42*abs(dot(normalize(n),vec3(-.29,.42,.86))):1.;color=vec4(kind==2?vec3(.48,1.,.87):rgb*light,1.);}');
gl.linkProgram(program);if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error("link");
gl.useProgram(program);
const loc=n=>gl.getUniformLocation(program,n);
function buf(data,type){let b=gl.createBuffer();gl.bindBuffer(type,b);gl.bufferData(type,data,gl.STATIC_DRAW);return b}
const pos=buf(P,gl.ARRAY_BUFFER),rgb=buf(C,gl.ARRAY_BUFFER),sta=S===P?pos:buf(S,gl.ARRAY_BUFFER),faces=buf(F,gl.ELEMENT_ARRAY_BUFFER),legs=buf(L,gl.ELEMENT_ARRAY_BUFFER);
gl.enableVertexAttribArray(0);gl.enable(gl.DEPTH_TEST);gl.depthFunc(gl.LEQUAL);
return (r,u,v,k,limit,depth,dpr)=>{
gl.viewport(0,0,canvas.width,canvas.height);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
gl.uniformMatrix3fv(loc('basis'),false,[r[0],u[0],v[0],r[1],u[1],v[1],r[2],u[2],v[2]]);
gl.uniform3f(loc('factor'),2*k/canvas.clientWidth,2*k/canvas.clientHeight,-.95/depth);
gl.uniform2f(loc('pan'),2*dx/canvas.clientWidth,-2*dy/canvas.clientHeight);
gl.uniform1f(loc('limit'),limit);gl.uniform1f(loc('span'),d.span[2]||1);
gl.uniform1i(loc('height'),$('colour').selectedIndex);
gl.bindBuffer(gl.ARRAY_BUFFER,pos);gl.vertexAttribPointer(0,3,gl.FLOAT,false,0,0);
gl.enableVertexAttribArray(1);gl.bindBuffer(gl.ARRAY_BUFFER,rgb);gl.vertexAttribPointer(1,3,gl.UNSIGNED_BYTE,true,0,0);
gl.uniform1f(loc('pointSize'),Math.max(2,Math.min(8,2*zoom))*dpr);gl.uniform1i(loc('kind'),mesh&&!asPoints?1:0);
if(mesh&&!asPoints){gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,faces);gl.drawElements(gl.TRIANGLES,F.length,gl.UNSIGNED_INT,0)}
else if(!wire)gl.drawArrays(gl.POINTS,0,count);
if(lines&&L.length){
gl.disable(gl.DEPTH_TEST);gl.disableVertexAttribArray(1);gl.bindBuffer(gl.ARRAY_BUFFER,sta);gl.vertexAttribPointer(0,3,gl.FLOAT,false,0,0);
gl.uniform1i(loc('kind'),2);gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,legs);
gl.drawElements(gl.LINES,L.length,gl.UNSIGNED_INT,0);gl.uniform1f(loc('pointSize'),5*dpr);gl.drawArrays(gl.POINTS,0,S.length/3);gl.enable(gl.DEPTH_TEST)}
}}
if(gl){try{paintGPU=gpu()}catch(e){gl=null;const fresh=canvas.cloneNode();canvas.replaceWith(fresh);canvas=fresh}}
if(!gl){screen=canvas.getContext("2d");$('meta').textContent+='  ·  CPU preview';if(F.length>450000){asPoints=true;$('points').disabled=true;$('meta').textContent+=' · points only'}}
function cpu(r,u,v,k,limit,depth,dpr){
const g=screen;g.setTransform(dpr,0,0,dpr,0,0);g.clearRect(0,0,canvas.clientWidth,canvas.clientHeight);
const dot=(a,p,i)=>a[0]*p[i]+a[1]*p[i+1]+a[2]*p[i+2];
function project(p){let out=new Float32Array(p.length);for(let i=0;i<p.length;i+=3){out[i]=canvas.clientWidth/2+dx+k*dot(r,p,i);out[i+1]=canvas.clientHeight/2+dy-k*dot(u,p,i);out[i+2]=dot(v,p,i)}return out}
const q=project(P),pt=(n)=>[q[n*3],q[n*3+1]],col=n=>$('colour').selectedIndex?'hsl('+(215-174*(P[3*n+2]/(d.span[2]||1)+.5))+',65%,59%)':'rgb('+C[3*n]+','+C[3*n+1]+','+C[3*n+2]+')';
if(mesh&&!asPoints){let order=[];for(let i=0;i<F.length;i+=3){const a=q[F[i]*3+2],b=q[F[i+1]*3+2],c=q[F[i+2]*3+2];if(Math.max(a,b,c)<=limit)order.push([a+b+c,i])}
order.sort((a,b)=>a[0]-b[0]);for(const [,i] of order){g.fillStyle=g.strokeStyle=col(F[i]);g.beginPath();g.moveTo(...pt(F[i]));g.lineTo(...pt(F[i+1]));g.lineTo(...pt(F[i+2]));g.closePath();g.fill();g.lineWidth=.6;g.stroke()}}
else if(!wire){for(let i=0;i<count;i++){if(q[i*3+2]<=limit){g.fillStyle=col(i);g.fillRect(...pt(i),2,2)}}}
if(lines&&L.length){const s=S===P?q:project(S);g.fillStyle=g.strokeStyle='#80ffdb';g.lineWidth=2;
for(let i=0;i<L.length;i+=2){let a=L[i]*3,b=L[i+1]*3;if(Math.max(s[a+2],s[b+2])>limit)continue;g.beginPath();g.moveTo(s[a],s[a+1]);g.lineTo(s[b],s[b+1]);g.stroke();for(let n of [a,b])g.fillRect(s[n]-2,s[n+1]-2,5,5)}}}
function draw(){
scheduled=false;
const W=canvas.clientWidth,H=canvas.clientHeight;if(!W||!H)return;
const dpr=Math.min(2,window.devicePixelRatio||1);
if(canvas.width!==Math.round(W*dpr)||canvas.height!==Math.round(H*dpr)){canvas.width=Math.round(W*dpr);canvas.height=Math.round(H*dpr)}
const a=yaw*rad,b=pitch*rad,c=Math.cos(a),s=Math.sin(a),h=Math.cos(b),t=Math.sin(b);
const r=[c,s,0],u=[-s*t,c*t,h],v=[s*h,-c*h,t];
const span=q=>Math.abs(q[0])*d.span[0]+Math.abs(q[1])*d.span[1]+Math.abs(q[2])*d.span[2];
const k=.84*Math.min(W/(span(r)||1e-8),H/(span(u)||1e-8),Math.min(W,H)/(.18*Math.hypot(...d.span)))*zoom;
const depth=Math.max(span(v)/2,Math.hypot(...d.span)*1e-6);
const cut=Number($('cut').value);$('percent').textContent=cut+'%';
(paintGPU||cpu)(r,u,v,k,cut?depth*(1-cut/50):depth*1.01,depth,dpr);
const raw=Math.min(W*.2,110)/k,p=10**Math.floor(Math.log10(raw)),m=[5,2,1].find(a=>a*p<=raw)*p;
$('distance').textContent=Number(m.toPrecision(4))+' '+d.unit;$('ruler').style.width=k*m+'px';
$('axis').style.transform='rotate('+Math.atan2(s,c*t)+'rad)';$('compass').hidden=Math.hypot(s,c*t)<.01;
$('legend').hidden=!$('colour').selectedIndex||wire;
for(const id of ['plan','orbit','side'])$(id).setAttribute('aria-pressed',mode===id);
$('points').setAttribute('aria-pressed',asPoints);$('survey').setAttribute('aria-pressed',lines)
}
function refresh(){if(!scheduled){scheduled=true;requestAnimationFrame(draw)}}
function fit(){dx=dy=0;zoom=1;refresh()}
function preset(id){mode=id;yaw=id==='orbit'?-18:0;pitch=id==='orbit'?40:id==='plan'?90:0;fit()}
function rotate(x,y){yaw+=x;pitch=Math.max(-90,Math.min(90,pitch+y));mode='orbit';refresh()}
function magnify(f){zoom=Math.max(.25,Math.min(40,zoom*f));refresh()}
for(let id of ['orbit','plan','side'])$(id).onclick=()=>preset(id);
$('fit').onclick=fit;$('points').onclick=()=>{asPoints=!asPoints;refresh()};$('survey').onclick=()=>{lines=!lines;refresh()};
$('minus').onclick=()=>magnify(.8);$('plus').onclick=()=>magnify(1.25);
$('cut').oninput=$('colour').onchange=refresh;
function reset(){asPoints=$('points').disabled;lines=true;$('cut').value=0;$('colour').selectedIndex=0;preset('orbit')}
$('reset').onclick=reset;
const pointers=new Map();
canvas.onpointerdown=e=>{canvas.setPointerCapture(e.pointerId);pointers.set(e.pointerId,[e.clientX,e.clientY])};
canvas.onpointermove=e=>{let p=pointers.get(e.pointerId);if(!p)return;
let x=e.clientX-p[0],y=e.clientY-p[1];pointers.set(e.pointerId,[e.clientX,e.clientY]);
if(pointers.size===2){let q=Array.from(pointers).find(([id])=>id!==e.pointerId)[1];let dist=z=>Math.max(1,Math.hypot(z[0]-q[0],z[1]-q[1]));magnify(dist([e.clientX,e.clientY])/dist(p));dx+=x/2;dy+=y/2}
else if(e.shiftKey||e.buttons===2){dx+=x;dy+=y;refresh()}else rotate(x*.35,y*.35)};
canvas.onpointerup=canvas.onpointercancel=canvas.onlostpointercapture=e=>pointers.delete(e.pointerId);
canvas.oncontextmenu=e=>e.preventDefault();canvas.onwheel=e=>{e.preventDefault();magnify(Math.exp(-e.deltaY*.001))};
canvas.onkeydown=e=>{let f={Home:reset,ArrowLeft:()=>rotate(-5,0),ArrowRight:()=>rotate(5,0),ArrowUp:()=>rotate(0,5),ArrowDown:()=>rotate(0,-5),'+':()=>magnify(1.2),'-':()=>magnify(.8)}[e.key];if(f){e.preventDefault();f()}};
window.addEventListener('resize',refresh);new ResizeObserver(refresh).observe(canvas);refresh();
</script></body></html>"""

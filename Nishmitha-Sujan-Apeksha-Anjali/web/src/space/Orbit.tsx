import {useLayoutEffect,useRef,useState,type ReactNode} from "react";
import Lenis from "lenis";
import "lenis/dist/lenis.css";
import black from "./black.frag?raw";
import eclipse from "./eclipse.frag?raw";

declare global { interface Window { __go?:()=>void } }
export const capture=new URLSearchParams(location.search).has("capture");
export const still=()=>matchMedia("(prefers-reduced-motion: reduce)").matches;
export const clamp=(x:number)=>Math.max(0,Math.min(1,x));
let scroll:Lenis|null=null;
export function jump(top:number){
  if(scroll)scroll.scrollTo(top,{immediate:true});
  else window.scrollTo({top,behavior:"instant"});
}
export function glide(top:number,duration=.75,onComplete?:()=>void){
  if(!scroll||still()||Math.abs(scrollY-top)<1){jump(top);onComplete?.();return}
  scroll.scrollTo(top,{duration,easing:t=>t<.5?4*t**3:1-(-2*t+2)**3/2,onComplete});
}
export async function toLogin(){
  const fade=document.querySelector<HTMLElement>(".login-fade")!;
  if(fade.classList.contains("busy"))return;
  await new Promise<void>(resolve=>requestAnimationFrame(()=>resolve()));
  if(!fade.isConnected)return;
  const el=document.getElementById("login")!;
  const destination=()=>scrollY+el.getBoundingClientRect().top-Math.max(0,(innerHeight-el.offsetHeight)/2);
  const top=destination();
  const arrive=()=>{
    if(!el.isConnected)return;
    if(Math.abs(destination()-scrollY)>2)jump(destination());
    el.focus({preventScroll:true});
  };
  const distance=Math.abs(scrollY-top)/innerHeight;
  if(distance<2||still()){
    glide(top,.42+.2*distance,arrive);
    return;
  }
  fade.classList.add("busy");
  const cover=fade.animate([{opacity:0},{opacity:1}],{duration:220,easing:"ease-in-out",fill:"forwards"});
  try{
    await cover.finished;
    if(!el.isConnected)return;
    jump(destination());
    arrive();
    el.querySelector(".connect")?.animate([{translate:"0 12px",opacity:.75},{translate:"0 0",opacity:1}],{duration:420,easing:"ease-out"});
    cover.reverse();
    cover.playbackRate=-.62;
    await cover.finished;
  }finally{
    cover.cancel();
    fade.classList.remove("busy");
  }
}
let visited=false;
const frames=new Set<(now:number)=>void>();
export function frame(fn:(now:number)=>void){
  frames.add(fn);
  return ()=>{frames.delete(fn)};
}

export function useOrbit(signedOut:boolean){
  const returning=(visited||signedOut)&&!capture;
  const [ready,setReady]=useState(returning);
  const meter=useRef<HTMLDivElement>(null);
  const intro=useRef(returning?0:1);
  useLayoutEffect(()=>{
    const fast=still();
    const l=fast?null:new Lenis({lerp:.09,smoothWheel:true,anchors:{duration:1.4},prevent:el=>!!el.closest("dialog")});
    scroll=l;
    const root=document.documentElement;
    let zoomElapsed=0, previous=0;
    let loaded=false, start=capture?Infinity:performance.now(),done=returning?-2000:0,id=0,shown=returning;
    const allow=()=>{start=performance.now()};
    if(capture)window.__go=allow;
    const load=new Promise<void>(resolve=>document.readyState==="complete"?resolve():window.addEventListener("load",()=>resolve(),{once:true}));
    Promise.all([document.fonts.ready,load]).then(()=>{loaded=true});
    if(!returning){root.classList.add("launching");l?.stop()}
    const tick=(now:number)=>{
      l?.raf(now);
      if(!done){
        const p=clamp((now-start)/(fast?400:capture?1300:1800));
        const percent=Math.min(loaded?100:90,Math.floor((1-(1-p)**2)*100));
        const el=meter.current!;
        el.setAttribute("aria-valuenow",String(percent));
        el.style.setProperty("--pct",String(percent/100));
        if(percent===100)done=now;
      }else if(!shown||intro.current>0){
        // A slow frame during shader warm-up must not skip a chunk of the zoom.
        zoomElapsed+=Math.min(40,now-(previous||done));
        previous=now;
        const t=fast?1:clamp((zoomElapsed-160)/1800);
        // Ease the visible radius. The shader divides by 1 + 2.6 * uIntro.
        const progress=t*t*t*(10+t*(-15+6*t));
        intro.current=clamp((1-progress)/(1+2.6*progress));
        if(!shown&&(fast||zoomElapsed>1470)){
          root.classList.remove("launching");
          l?.start();visited=true;shown=true;setReady(true);
        }
      }
      frames.forEach(fn=>fn(now));
      id=requestAnimationFrame(tick);
    };
    id=requestAnimationFrame(tick);
    return ()=>{cancelAnimationFrame(id);l?.destroy();scroll=null;root.classList.remove("launching");delete window.__go};
  },[]);
  return {ready,meter,intro};
}

function visible(dd:number,R=1.028){
  if(dd>=1+R)return 1;
  if(dd<=R-1)return 0;
  const a=Math.acos((dd*dd+1-R*R)/(2*dd));
  const b=Math.acos((dd*dd+R*R-1)/(2*dd*R));
  return clamp(1-(a+R*R*b-.5*Math.sqrt((-dd+1+R)*(dd+1-R)*(dd-1+R)*(dd+1+R)))/Math.PI);
}

function renderer(canvas:HTMLCanvasElement,fragment:string){
  const gl=canvas.getContext("webgl2",{antialias:false,alpha:false,powerPreference:"high-performance"});
  if(!gl)return;
  const program=gl.createProgram();
  for(const [type,source] of [[gl.VERTEX_SHADER,"#version 300 es\nvoid main(){gl_Position=vec4(gl_VertexID==1?3.:-1.,gl_VertexID==2?3.:-1.,0.,1.);}"],[gl.FRAGMENT_SHADER,fragment]] as const){
    const shader=gl.createShader(type)!;
    gl.shaderSource(shader,source);gl.compileShader(shader);
    if(!gl.getShaderParameter(shader,gl.COMPILE_STATUS)){console.warn(gl.getShaderInfoLog(shader));return}
    gl.attachShader(program,shader);gl.deleteShader(shader);
  }
  gl.linkProgram(program);
  if(!gl.getProgramParameter(program,gl.LINK_STATUS)){console.warn(gl.getProgramInfoLog(program));return}
  gl.useProgram(program);
  const u=new Map<string,WebGLUniformLocation|null>();
  return {
    draw(values:Record<string,number|number[]>){
      gl.viewport(0,0,canvas.width,canvas.height);
      for(const [key,val] of Object.entries(values)){
        if(!u.has(key))u.set(key,gl.getUniformLocation(program,key));
        if(typeof val==="number")gl.uniform1f(u.get(key)!,val);
        else gl.uniform2fv(u.get(key)!,val);
      }
      gl.drawArrays(gl.TRIANGLES,0,3);
    },
    dispose(){gl.deleteProgram(program);gl.getExtension("WEBGL_lose_context")?.loseContext()}
  };
}

export function Orbit({intro,children}:{intro?:{current:number};children:ReactNode}){
  const wrap=useRef<HTMLElement>(null);
  const cv=useRef<HTMLCanvasElement>(null);
  useLayoutEffect(()=>{
    const canvas=cv.current!,section=wrap.current!,pin=canvas.parentElement!;
    const reduced=still();
    const quad=renderer(canvas,intro?black:eclipse);
    if(!quad)pin.classList.add("no-gl");
    let time=0,phase=0,energy=0,moon=0,last=0,ema=16,scale=intro ? .95 : .7;
    let holdScaleUntil=0;
    let x=9,y=9,px=0,py=0,prior=-1,drawn=0;
    const move=(ev:PointerEvent)=>{
      const b=canvas.getBoundingClientRect();
      x=(ev.clientX-b.width/2)/b.height;
      y=(b.height/2-ev.clientY+b.top)/b.height;
    };
    const leave=()=>{x=y=9};
    window.addEventListener("pointermove",move);
    document.addEventListener("pointerleave",leave);
    const off=frame(now=>{
      const box=section.getBoundingClientRect();
      if(box.bottom<0||box.top>innerHeight){last=0;return}
      const p=reduced?(intro?0:1):clamp(-box.top/Math.max(1,box.height-innerHeight));
      const width=pin.clientWidth,height=pin.clientHeight;
      const aspect=width/height;
      if(p!==prior){
        pin.style.setProperty("--p",String(p));
        pin.style.setProperty("--flood",String(clamp((p-.9)/.08)));
        pin.style.setProperty("--end",String(clamp((p-.7)/.25)));
        if(intro){
          const t=clamp(p/.17);
          pin.style.setProperty("--hero-fade",String(t*t*(3-2*t)));
          pin.inert=p>=.17;
        }
        prior=p;
      }
      if(!quad||!height)return;
      if(reduced && drawn && now-drawn<1000/12 && intro?.current!==1)return;
      drawn=now;
      const dt=last?Math.min(100,now-last):16;last=now;
      // Tune during loading, then keep the drawing buffer stable through the title reveal.
      if(intro && intro.current>0 && intro.current<1)holdScaleUntil=now+1200;
      if(!capture && now>=holdScaleUntil){
        ema=ema*.84+dt*.16;
        if(ema>26&&scale>.32){scale*=.85;ema=18}
        else if(ema<13&&scale<.95){scale+=.05;ema=16}
      }
      // Apply adaptive scaling to the capped resolution too, including high-DPI displays.
      const budget=intro&&width>760?2.4e6:9e5;
      const limit=Math.sqrt(budget/(width*height));
      const res=capture?Math.min(scale*Math.min(2,devicePixelRatio),limit):scale*Math.min(2,devicePixelRatio,limit);
      const w=Math.round(width*res),h=Math.round(height*res);
      if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h}
      time+=reduced?0:dt/1000;
      const base={uRes:[w,h],uMouse:reduced?[9,9]:[x,y],uTime:time};
      if(intro){
        const d=clamp(p/.92),e=d*d*(3-2*d),zoom=Math.max(1,.95/aspect),lift=aspect<.8?.22:.1;
        const follow=1-Math.exp(-dt/200);
        px+=((x===9?0:x)-px)*follow;py+=((y===9?0:y)-py)*follow;
        const target=e<.05&&intro.current<.05?clamp((.55-Math.hypot(x,y-lift/zoom))/.45)**1.4:0;
        energy+=(target+e*.6-energy)*(1-Math.exp(-dt/360));
        phase+=dt/1000*(reduced?.08:.32+energy*.8+e*2.2);
        quad.draw({...base,uPar:reduced?[0,0]:[px*2,py*2],uPhase:phase,uDive:e,uEnergy:reduced?0:energy,uLift:lift,uZoom:zoom,uIntro:intro.current});
      }else{
        moon+= (clamp(p/.8)-moon)*(reduced?1:1-Math.exp(-dt/130));
        const mx=(1-moon)*2.35,my=(1-moon)*.45;
        quad.draw({...base,uMoon:[mx,my],uFrac:visible(Math.hypot(mx,my)),uR:aspect<.8?.13:.16});
      }
    });
    return ()=>{off();quad?.dispose();window.removeEventListener("pointermove",move);document.removeEventListener("pointerleave",leave)};
  },[intro]);
  return <section ref={wrap} className={intro?"hero":"totality"}>
    <div className="orbit-pin"><canvas ref={cv} aria-hidden="true"/>{children}</div>
  </section>;
}

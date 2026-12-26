import {useLayoutEffect,useEffect,useRef,useState,type CSSProperties} from "react";
import {getPage,type Paper} from "../api";
import type {Target} from "../PagePane";
import {capture,clamp,frame,still,jump,glide} from "./Orbit";

import neurons from "../visuals/neurons.webp";
import genome from "../visuals/genome.webp";
import medicine from "../visuals/medicine.webp";
import compute from "../visuals/compute.webp";
import android from "../visuals/android.webp";
import servers from "../visuals/servers.webp";
import satellite from "../visuals/satellite.webp";
import wafer from "../visuals/wafer.webp";
import network from "../visuals/network.webp";
import telescope from "../visuals/telescope.webp";
import robotics from "../visuals/robotics.webp";
import assembly from "../visuals/assembly.webp";
import galaxy from "../visuals/galaxy.webp";
import quantum from "../visuals/quantum.webp";
import engineer from "../visuals/engineer.webp";
import researcher from "../visuals/researcher.webp";
import fibers from "../visuals/fibers.webp";
import rover from "../visuals/rover.webp";
import observatory from "../visuals/observatory.webp";
import cell from "../visuals/cell.webp";
const film=[neurons,servers,satellite,wafer,network,genome,telescope,robotics,assembly,galaxy,compute,quantum,engineer,researcher,fibers,medicine,rover,observatory,cell,android];

function rng(seed:number){
  let a=seed;
  return ()=>{
    a=(a+0x6d2b79f5)|0;
    let t=Math.imul(a^(a>>>15),1|a);
    t=(t+Math.imul(t^(t>>>7),61|t))^t;
    return ((t^(t>>>14))>>>0)/4294967296;
  };
}
const random=rng(29);
const angles=film.slice(0,10).map((_,i)=>i/10*Math.PI*2*2.618+random()*.9);
const frames=film.map((src,i)=>({
  src,th:angles[i%10]!+(i>=10?Math.PI+(random()-.5)*.6:0),
  rad:.55+random()*.55,t0:i/film.length*.78+random()*.04,
  rot:(random()-.5)*10,w:15+random()*10,ratio:random()>.5?"4/5":"3/2"
}));
const loading=capture?"eager":"lazy";
const pad=(i:number)=>String(i).padStart(2,"0");

function Counter({value}:{value:number}){
  return <span className="digits" aria-label={String(value)}>{String(value).split("").map((c,i)=>
    <span key={i} aria-hidden="true"><i style={{"--digit":Number(c),transitionDelay:i*70+"ms"} as CSSProperties}>0123456789</i></span>)}</span>;
}

export function Journey({papers,pages}:{papers:number;pages:number}){
  const text=useRef<HTMLParagraphElement>(null);
  const tunnel=useRef<HTMLDivElement>(null);
  useEffect(()=>{
    const paragraph=text.current!,track=tunnel.current!;
    const words=paragraph.querySelectorAll("span[data-word]");
    const cards=track.querySelectorAll("img");
    const reduced=still();
    let prev=-1, lastProgress=-1, lastWidth=0, lastHeight=0;
    return frame(()=>{
      const b=paragraph.getBoundingClientRect(),h=innerHeight;
      const lit=reduced?1:clamp((h-b.top)/(h+b.height)*2-.22);
      if(prev!==lit){
        words.forEach((el,i)=>el.classList.toggle("lit",lit*words.length>i));
        paragraph.classList.toggle("lit",lit>.28);prev=lit;
      }
      const box=track.getBoundingClientRect();
      if(reduced||box.bottom<0||box.top>h)return;
      const p=clamp(-box.top/(box.height-h));

      if(p===lastProgress&&lastWidth===innerWidth&&lastHeight===h)return;
      lastProgress=p;lastWidth=innerWidth;lastHeight=h;
      track.style.setProperty("--k",String(clamp(p/.1)));
      cards.forEach((el,i)=>{
        const it=frames[i]!,q=(p-it.t0)/.32;
        if(q<=0||q>=1){
          if(el.style.visibility!=="hidden")el.style.visibility="hidden";
          return;
        }
        const x=Math.cos(it.th)*it.rad*innerWidth*.5;
        const y=Math.sin(it.th)*it.rad*h*.5;
        el.style.visibility="visible";
        el.style.opacity=String(clamp(q/.25)**2*(1-clamp((q-.78)/.2)));
        el.style.transform=`translate(-50%,-50%) translate3d(${x}px,${y}px,${-3200+q*4000}px) rotate(${it.rot}deg)`;
        el.style.zIndex=String(Math.round(q*100));
      });
    });
  },[]);
  return <section id="why">
    <p ref={text} className="statement wrap">
      {papers>0&&<><Counter value={papers}/> papers. <Counter value={pages}/> pages. </>}
      {"You remember the claim. Where did you read it? Citefold takes you back to the sentence.".split(" ").map((w,i)=><span data-word key={i}>{w} </span>)}
    </p>
    <div ref={tunnel} className="tunnel"><div>
      <div className="film-space">{frames.map(({src,w,ratio})=><img key={src} loading={loading} src={src} alt="" style={{width:w+"vw",aspectRatio:ratio}}/>)}</div>
      <p><b>Which model did Voyager use?</b> One question cuts through the stack. The answer is on page six.</p>
    </div></div>
  </section>;
}

// Warm the twelve covers while the intro plays. Bound concurrent PDF renders
// so a user opening a citation doesn't queue behind the whole reading list.
function useCovers(items:Paper[]){
  const ids=items.map(p=>p.paper_id).join(",");
  const [covers,setCovers]=useState<Record<string,string>>({});
  useEffect(()=>{
    const abort=new AbortController();
    const queue=ids.split(",");
    async function load(){
      while(!abort.signal.aborted){
        const id=queue.shift();
        if(!id)return;
        try{
          const src=import.meta.env.VITE_HOSTED==="true"
            ? "./covers/"+encodeURIComponent(id)+".webp"
            : (await getPage(id,1,"",abort.signal)).image;
          const image=new Image();
          image.src=src;
          await image.decode();
          if(!abort.signal.aborted)setCovers(prev=>({...prev,[id]:src}));
        }catch{ /* Keep the title card if the PDF is unavailable. */ }
      }
    }
    void load();
    void load();
    return ()=>abort.abort();
  },[ids]);
  return covers;
}

const ROT0=.12,STEP=.32;
export function ReadingList({items,view}:{items:Paper[];view:(t:Target)=>void}){
  const root=useRef<HTMLElement>(null);
  const [index,setIndex]=useState(0);
  const drag=useRef<{x:number;start:number}|null>(null);
  const active=items[index]!;
  const covers=useCovers(items);
  useLayoutEffect(()=>{
    const section=root.current!;
    const pin=section.firstElementChild as HTMLElement;
    if(still())return;
    let prior=-1,priorWidth=0;
    return frame(()=>{
      const b=section.getBoundingClientRect();
      if(b.top>innerHeight||b.bottom<0)return;
      const t=-b.top/innerHeight;
      if(prior===t&&priorWidth===innerWidth)return;
      priorWidth=innerWidth;
      prior=t;
      const g=clamp(1+t);
      pin.style.clipPath=g===1?"none":"circle("+g*g*(3-2*g)*Math.hypot(innerWidth,innerHeight)/2+"px at 50% 50%)";
      setIndex(Math.max(0,Math.min(items.length-1,Math.round((t-ROT0)/STEP))));
    });
  },[items.length]);
  function go(i:number,dragging=false){
    const n=Math.min(items.length-1,Math.max(0,i));
    if(still())setIndex(n);
    else {
      const y=scrollY+root.current!.getBoundingClientRect().top+(ROT0+n*STEP)*innerHeight;
      if(dragging)jump(y);
      else glide(y,.32);
    }
  }
  useEffect(()=>{
    const key=(e:KeyboardEvent)=>{
      const box=root.current!.getBoundingClientRect();
      if(box.top>1||box.bottom<innerHeight-1||document.querySelector("dialog[open]"))return;
      if(e.key==="ArrowLeft"||e.key==="ArrowRight"){e.preventDefault();go(index+(e.key==="ArrowLeft"?-1:1))}
    };
    window.addEventListener("keydown",key);
    return ()=>window.removeEventListener("keydown",key);
  });
  return <section id="library" style={{"--travel":(ROT0+(items.length-1)*STEP+.2)*100+"vh"} as CSSProperties} className="wheel-area" ref={root} aria-label="Paper carousel">
    <div className="wheel-pin"><div className="wheel-body">
      <small>The reading list　/　{pad(index+1)} of {pad(items.length)}</small>
      <h3 key={active.paper_id}>{active.title}</h3>
      <div className="cards"
        onPointerDown={e=>{
          if(e.button!==0)return;
          drag.current={x:e.clientX,start:index};
          e.currentTarget.setPointerCapture(e.pointerId);
        }}
        onPointerMove={e=>{
          const d=drag.current;
          if(!d)return;
          const dx=d.x-e.clientX;
          const gap=Math.min(innerWidth*.42,innerHeight*.28,260);
          go(d.start+Math.round(dx/gap),true);
        }}
        onPointerUp={e=>{
          const d=drag.current;
          if(d&&Math.abs(e.clientX-d.x)>28&&index===d.start)go(index+Math.sign(d.x-e.clientX));
          drag.current=null;
        }}
        onPointerCancel={()=>{drag.current=null}}>
        {items.map((p,i)=><div key={p.paper_id} style={{"--d":i-index,"--y":(i-index)**2} as CSSProperties}>
          <span className="paper-cover">{covers[p.paper_id]?<img alt="" src={covers[p.paper_id]} draggable={false}/>:<span>{p.title}</span>}</span><b>{p.short}</b></div>)}
      </div>
      <div className="wheel-actions">
        <button aria-label="Previous paper" disabled={!index} onClick={()=>go(index-1)}><span aria-hidden="true">←</span></button>
        <button onClick={()=>view({name:active.short,paper:active.paper_id,page:1,quote:""})}>Sign in to read <span aria-hidden="true">↗</span></button>
        <button aria-label="Next paper" disabled={index===items.length-1} onClick={()=>go(index+1)}><span aria-hidden="true">→</span></button>
      </div>
    </div></div>
  </section>;
}

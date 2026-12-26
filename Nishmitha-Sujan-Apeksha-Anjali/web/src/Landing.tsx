import "@fontsource-variable/archivo/wdth.css";
import { useEffect, useRef, useState, type ReactNode } from "react";
import {getPage,type PageView,type Paper} from "./api";
import {Orbit,useOrbit} from "./space/Orbit";
import {Journey,ReadingList} from "./space/Journey";
import { ArrowRight, Wordmark, Out } from "./icons";
import { type Target } from "./PagePane";
import "./landing.css";
import {Line} from "./Trip";
import {PaperMap} from "./PaperMap";
import {stops,shortName} from "./run";
import {saveNote} from "./export";
import {useWorkflow,Typing} from "./Workflow";

import "./space/story.css";



const samples = [
  {name:"Voyager",paper:"2305.16291",
   question:"Which embedding model did Voyager use?"},
  {name:"MemGPT",paper:"2310.08560",
   question:"How does MemGPT manage its own memory?"},
  {name:"MemInsight",paper:"2503.21760",
   question:"What are the two perspectives in MemInsight?"},
  {name:"Reflexion",paper:"2303.11366",question:"Where does Reflexion store reflective text in episodic memory?"},
  {name:"HippoRAG",paper:"2405.14831",question:"How does HippoRAG use knowledge graphs and Personalized PageRank?"},
];

function Evidence({item,open}:{item:Target;open:()=>void}){
  const [view,set]=useState<PageView|null>(null);
  const [failed,fail]=useState(false);
  const host=useRef<HTMLButtonElement>(null);
  useEffect(()=>{
    const stop=new AbortController();
    const observer=new IntersectionObserver(([entry])=>{
      if(!entry?.isIntersecting)return;
      observer.disconnect();
      getPage(item.paper,item.page,item.quote,stop.signal).then(async page=>{
        const image=new Image();
        image.src=page.image;
        await image.decode();
        if(!stop.signal.aborted)set(page);
      }).catch(()=>{if(!stop.signal.aborted)fail(true)});
    },{rootMargin:"500px"});
    observer.observe(host.current!);
    return ()=>{observer.disconnect();stop.abort()};
  },[item.paper,item.page,item.quote]);
  const marks=view?.marks??[];
  const center=marks.length?marks.reduce((a,m)=>a+m[1]+m[3]/2,0)/marks.length:.32;
  return <button ref={host} className="evidence" onClick={open} aria-label={"Sign in to expand "+item.name+" page "+item.page}>
    <span className="source-bar">{item.name}.pdf <span>Page {item.page}{view&&" / "+view.pages}</span><Out/></span>
    <span className="page-window">
      {view?<span className="page-image" style={{aspectRatio:view.width+"/"+view.height,transform:"translateY(-"+Math.min(73,Math.max(27,center*100))+"%)"}}>
        <img src={view.image} alt={"Page "+item.page+" of "+item.name}/>
        {marks.map(([x,y,w,h],i)=><i key={i} style={{left:x*100+"%",top:y*100+"%",width:w*100+"%",height:h*100+"%",animationDelay:i*.12+"s"}}/>)}
      </span>:failed?"Preview unavailable. Open the source ↗":"Loading page…"}
    </span>
    <span className="source-foot">{marks.length?"[1]  Matching passage":"Original PDF"}<span>Sign in to expand ↗</span></span>
  </button>;
}

function Example({locked,search,disabled,catalog}:Pick<LandingProps,"catalog"|"locked"|"search"|"disabled">){
  const [query,write]=useState("");
  const [active,select]=useState(0);
  const item=samples[active]!;
  const {host,visible,run}=useWorkflow(item.question,locked);
  const name=(id:string)=>{const p=catalog.find(x=>x.paper_id===id);return p?shortName(p):id};
  const citation=run.result?.answer.citations.find(c=>c.verified&&c.page>0);
  const target=citation?{paper:citation.paper_id,name:name(citation.paper_id),page:citation.page,quote:citation.quote}:null;
  return <section className="sample wrap" id="example" aria-label="Interactive research example">
    <div className="demo-head"><h2>Ask. <em>Verify.</em></h2>
      <p>Choose a paper to watch Citefold search the local library and highlight the matching passage. Or ask your own question.</p>
    </div>
    <div className="demo-shell" ref={host}>
      <div className="demo-toolbar">
        <div className="kicker"><Wordmark/></div>
        <div className="examples-list" role="group" aria-label="Choose an example paper">
          {samples.map((sample,i)=><button key={sample.paper} aria-pressed={i===active} onClick={()=>{select(i)}}>{sample.name}</button>)}
        </div>
      </div>
      <div className="case-grid">
        <div className="spread">
          <div key={item.paper} className="exchange">
            <small>Local search</small>
            <h3>{visible?<Typing text={item.question}/>:item.question}</h3>
            {target&&citation&&run.result?<div className="exchange">
              <p>Matching passage · {target.name}, page {target.page} <button className="ref-demo" aria-label="Open citation" onClick={()=>search(target)}>[{citation.n}]</button></p>
              <blockquote><Typing text={"“"+target.quote+"”"} interval={16}/></blockquote>
              <button className="paper-link" onClick={()=>search(target)}>Sign in to inspect the page <Out/></button>
              <button className="save-example" onClick={()=>saveNote(run.result!)}>Download answer and sources ↓</button>
            </div>:run.phase==="running"?<ol className="trail">
              {run.steps.map(s=><Line key={s.i} step={s} n={1} name={name}/>)}
              {run.live&&<Line key={run.live.i} step={run.live} n={1} name={name} live/>}
            </ol>:<p>{run.result?"No verified passage found. Try another paper.":"Local preview unavailable. Try searching the library."}</p>}
          </div>
          {!locked&&<form role="search" className="ask-field" onSubmit={e=>{e.preventDefault();void search(query.trim()||item.question)}}>
            <input aria-label="Search the local paper library" maxLength={2000} placeholder="Ask the library a question…" value={query} onChange={e=>write(e.target.value)}/>
            <button aria-label={query.trim()?"Search papers":"Run example question"} disabled={disabled}><ArrowRight/></button>
          </form>}
        </div>
        {locked?<div className="locked-demo"><button onClick={()=>search()}>Unlock PDF previews →</button></div>:
          target?<Evidence key={item.paper} item={target} open={()=>search(target)}/>:
          <div className="map-frame" data-lenis-prevent>
            <PaperMap papers={catalog} visitors={[]} stops={stops(run.steps)} citations={run.result?.answer.citations??[]} live={run.live} focus={null}
              onPage={(paper,page)=>search({name:name(paper),paper,page,quote:""})}
              onName={p=>write("What does "+shortName(p)+" say about ")}/>
          </div>}
      </div>
    </div>
  </section>;
}

type LandingProps={
  signedOut:boolean; children:ReactNode; locked:boolean; catalog:Paper[]; papers:number; pages:number;
  search:(intent?:string|Target)=>void; disabled:boolean;
};

export function Landing({signedOut,children,locked,papers,pages,search,disabled,catalog}:LandingProps){
  const {meter,ready,intro}=useOrbit(signedOut);
  const [menu,toggle]=useState(false);
  const nav=useRef<HTMLElement>(null);
  useEffect(()=>{
    const bar=nav.current!;
    const links=Array.from(bar.querySelectorAll("a"));
    let previous:HTMLAnchorElement|undefined;
    const track=(event?:Event)=>{
      if(!bar.isConnected)return;
      const active=links.find(a=>{
        const rect=document.querySelector(a.hash)?.getBoundingClientRect();
        return rect&&rect.top<innerHeight*.6&&rect.bottom>innerHeight*.4;
      });
      if(active===previous&&event?.type==="scroll")return;
      previous=active;
      bar.style.setProperty("--x",(active?.offsetLeft??0)+"px");
      bar.style.setProperty("--w",(active?.offsetWidth??0)+"px");
      links.forEach(a=>a.setAttribute("aria-current",a===active?"location":"false"));
    };
    track();
    window.addEventListener("scroll",track);
    window.addEventListener("resize",track);
    return ()=>{window.removeEventListener("scroll",track);window.removeEventListener("resize",track)};
  },[catalog.length,ready,menu]);
  const start=<button className="begin" disabled={disabled} onClick={()=>search()}>{locked?"Unlock Citefold":"Sign in to Citefold"} <ArrowRight/></button>;
  return <main className={"landing"+(ready?" is-ready":"")} id="top">
    {!ready&&<div className="loader" role="progressbar" aria-label="Loading Citefold" aria-valuemin={0} aria-valuemax={100} ref={meter}><i/></div>}
    <header className="mast" onKeyDown={e=>{if(e.key==="Escape")toggle(false)}}>
      <a href="#top" className="brand" onClick={()=>toggle(false)}><Wordmark/></a>
      <nav ref={nav} aria-label="Landing page" className={menu?"expanded":""} onClick={()=>toggle(false)}>
        <a href="#example">How it works</a>{catalog.length>0&&<a href="#library">Papers</a>}<a href="#faq">FAQ</a>
      </nav>
      <button className="go-in" onClick={()=>{toggle(false);search()}}>{locked?"Unlock":"Sign in"} <span aria-hidden="true">↗</span></button>
      <button className="burger" aria-label="Menu" aria-expanded={menu} onClick={()=>toggle(!menu)}>{menu?"×":"☰"}</button>
    </header>
    <Orbit intro={intro}>
      <div className="hero-copy">
        <h1><span>Ask a paper.</span>{" "}<span>Get the page.</span></h1>
        <p>Search research papers, compare findings and trace each citation to the exact lines in the PDF.</p>
        <div className="actions">{start}</div>
      </div>
      <a className="drift" href="#why">Scroll to explore ↓</a>
    </Orbit>
    <Journey papers={papers} pages={pages} />
    <Example catalog={catalog} locked={locked} search={search} disabled={disabled}/>
    {catalog.length>0&&<ReadingList items={catalog.slice(0,12)} view={search}/>}
    <Orbit>
      <div className="definition"><b>Citefold</b> <i>/saɪt·foʊld/</i><p>A place to keep your answer and the evidence behind it together.</p></div>
      <div className="closing-copy"><h2>Start with<br/>a question.</h2>{start}</div>
    </Orbit>
    <div className="login-fade" aria-hidden="true"/>
    {children}
    <section id="faq" className="questions wrap">
      <h2>Frequently asked questions</h2>
      <div>{[
        ["Do I need an API key?",import.meta.env.VITE_HOSTED === "true" ? "Search the library without a key, or connect Gemini or Groq to summarize matching passages." : "Local search works without a model key. It returns passages from the downloaded papers. Connect Gemini or Groq for synthesized answers and research beyond the collection."],
        ["What does a verified quote mean?","Citefold checks that the quoted words occur in the source passage. Read the surrounding page to decide whether they support the answer."],
        ["Where does my data go?",import.meta.env.VITE_HOSTED === "true" ? "Citefold searches the hosted library. With a model connected, your key, question and matching passages go through the server to your chosen provider. History stays in this browser tab." : "Local search runs on the Citefold server. In model mode, your provider receives your question and relevant passages. Full search can send search terms to arXiv. The server saves research traces under its retention settings."],
        ["What happens when I sign out?",import.meta.env.VITE_HOSTED === "true" ? "Signing out clears your key and this tab’s search history. Reloading also disconnects the model." : "Your provider session ends and the browser clears its session history. Download notes you want to keep before signing out. Closing the tab alone leaves the server session active until expiry."],
      ].map(([title,text])=><details key={title}><summary>{title}</summary><p>{text}</p></details>)}</div>
    </section>
    <footer className="wrap"><a className="brand" href="#top"><Wordmark/></a><div><strong>Research library</strong><p>{papers?papers+" papers · "+pages+" pages":"Library count unavailable"}</p>
      {catalog.length>0&&<a href="#library">Reading list</a>}</div>
      <div><strong>Using Citefold</strong><a href="#example">How citations work</a><a href="#faq">Keys, privacy and sessions</a></div>
      {start}</footer>
  </main>;
}

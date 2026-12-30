import {switchScreen} from "./motion";
import { useEffect, useState, type FormEvent } from "react";
import { App } from "./App";
import { ApiError, connect, disconnect, getCapabilities, getPapers, type Paper, type Provider } from "./api";
import { accessKey, connection, setAddress } from "./store";
import { ArrowRight, Out } from "./icons";
import "./login.css";
import { Landing } from "./Landing";

const names = {gemini:"Gemini", groq:"Groq", local:"Local"};
const links = {gemini:"https://aistudio.google.com/apikey",groq:"https://console.groq.com/keys"};

function PageTrail() {
  return <svg className="page-trail" viewBox="0 0 132 56" aria-hidden="true">
    {[-2,-1,0,1,2].map(i => <g key={i} transform={`translate(${66+24*i} ${25+i*i*1.6}) rotate(${i*9})`}>
      <rect x="-13" y="-18" width="26" height="36" rx="3.5" fill={i===0?"var(--mark)":"var(--bg)"} stroke={i===0?"var(--ink)":"var(--page-edge)"} strokeWidth="1.4"/>
      <path d="M-7 -9H7 M-7 -4H7 M-7 1H3" fill="none" stroke={i===0?"#111":"var(--page-edge)"} strokeWidth="1.6"/>
    </g>)}
    <path d="M18 37V44Q18 50 24 50H60Q66 50 66 44V34" fill="none" stroke="var(--ink)" strokeWidth="2.5"/>
    <circle cx="18" cy="37" r="4" fill="var(--ink)"/><rect x="62" y="30" width="8" height="8" rx="1" fill="#111"/>
  </svg>;
}

import {toLogin} from "./space/Orbit";
import type {Target} from "./PagePane";

export function Login(){
  const [pending,queue]=useState<string|Target>();
  const [account,setAccount]=useState<{provider:Provider;model:string;initialSearch?:string;initialPage?:Target}|null>(null);
  const [choice,choose]=useState<"gemini"|"groq">("gemini");
  const [signedOut,setSignedOut]=useState(false);
  const [opening,setOpening]=useState(false);
  const [key,setKey]=useState(""),[visible,show]=useState(false),[locked,lock]=useState(false);
  const [error,fail]=useState(""),[busy,wait]=useState(false),[ready,loaded]=useState(false);
  const [enabled,enable]=useState(true),[stats,count]=useState({papers:0,pages:0,catalog:[] as Paper[]});
  async function load(){
    try{
      const caps=await getCapabilities();
      enable(caps.providers); lock(false);
      if(caps.provider) setAccount({provider:caps.provider,model:caps.model});
      const papers=await getPapers();
      count({catalog:papers,papers:papers.length,pages:papers.reduce((a,p)=>a+p.pages,0)});
    }catch(e){
      if(e instanceof ApiError && e.status===401) {
        lock(true);count({catalog:[],papers:0,pages:0});
        if(accessKey.get()) {accessKey.set("");fail("The server access key was not accepted.");}
      }
      else fail(e instanceof Error?e.message:"Unable to reach Citefold.");
    }finally{loaded(true)}
  }
  useEffect(()=>{
    const expired=()=>{requestAnimationFrame(()=>document.getElementById("login")?.scrollIntoView());setAccount(null);setAddress("");fail("Your session expired. Connect again to continue.");};
    window.addEventListener("rpa-expired",expired);
    void load();
    return ()=>window.removeEventListener("rpa-expired",expired);
  },[]);
  async function enter(provider:Provider){
    if(busy) return;
    setOpening(!locked && provider==="local"); wait(true); fail("");
    try {
      if(locked){
        accessKey.set(key.trim());setKey("");show(false);
        await load();
        return;
      }else{
        const {provider:name,model}=await connect(provider,provider==="local"?"":key.trim());
        setKey("");show(false);
        await switchScreen(()=>{
          setAddress("");
          window.scrollTo({top:0,behavior:"instant"});
          setAccount({provider:name,model,
            initialSearch:typeof pending==="string"?pending:undefined,
            initialPage:typeof pending==="object"?pending:undefined});
          queue(undefined);
        });
      }
    }catch(e){
      if(e instanceof ApiError && e.status===401) lock(true);
      fail(e instanceof Error?e.message:"Connection failed. Try again.");
    }finally{wait(false)}
  }
  async function exit(){
    const leaving=switchScreen(()=>{
      setSignedOut(true);
      setAccount(null);setAddress("");window.scrollTo({top:0,behavior:"instant"});setKey("");show(false);wait(true);fail("");
    });
    const pending=disconnect();
    connection.clear();
    accessKey.set("");
    try {await pending;}
    catch {fail("Signed out on this device. The server session may remain until it expires.");}
    finally {await leaving;wait(false);void load();}
  }
  if(account) return <App {...account} initialPapers={stats.catalog} onExit={()=>void exit()}/>;
  const submit=(e:FormEvent)=>{e.preventDefault();void enter(choice)};
  return <Landing signedOut={signedOut} search={intent=>{queue(intent);toLogin()}} disabled={busy||!ready} locked={locked} {...stats}>
    <section id="login" className="login entry" tabIndex={-1} aria-label="Connect to Citefold">
      <form onSubmit={submit} className="connect" aria-busy={busy}>
        <PageTrail/>
        {pending&&<small>{typeof pending==="string"?"Your question is ready":pending.name+" · page "+pending.page}</small>}
        <h2>{locked?"Unlock Citefold":enabled?"Sign in to Citefold":"Open your library"}</h2>
        <p className="intro">{locked?"Use the access key from your server administrator.":enabled?"Connect a model to ask questions across papers.":"Search your papers and check quotes on the page."}</p>
        {!locked && enabled && <fieldset className="providers">
          <legend className="sr">Model provider</legend>
          {(["gemini","groq"] as const).map(p=><button type="button" key={p} aria-pressed={choice===p} disabled={busy}
            onClick={()=>{if(choice!==p){choose(p);setKey("");show(false);fail("")}}}>
            {p==="gemini"?<svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24"><path fill="#5185fa" d="M12 0Q13 11 24 12Q13 13 12 24Q11 13 0 12Q11 11 12 0"/></svg>:
              <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" stroke="#f3562a" strokeWidth="3" fill="none"><path d="M12 16a7 7 0 1 1 7-7v5a7 7 0 0 1-7 7H6"/></svg>}
            {names[p]}
          </button>)}
        </fieldset>}
        {(locked||enabled)&&<>
          <div className="key-label">
            <label htmlFor="provider-key">{locked?"Server access key":names[choice]+" API key"}</label>
            {!locked&&<a href={links[choice]} rel="noreferrer" target="_blank">Get a key <Out/></a>}
          </div>
          <div className="key-input">
            <input id="provider-key" type={visible?"text":"password"} value={key} onChange={e=>{setKey(e.target.value);fail("")}}
              autoComplete="off" autoCapitalize="none" spellCheck={false} maxLength={512} disabled={busy}
              aria-describedby={locked?undefined:"key-info"} placeholder={locked?"Enter access key":"Paste your "+names[choice]+" key"}/>
            <button type="button" aria-label={visible?"Hide key":"Show key"} onClick={()=>show(!visible)}>
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
                <path d="M2 12Q12 -3 22 12Q12 27 2 12Z"/><circle cx="12" cy="12" r="3.2"/>{visible&&<path d="M3 3L21 21"/>}
              </svg>
            </button>
          </div>
        </>}
        {error&&<p role="alert">{error}</p>}
        {(locked||enabled)&&<button className="primary" disabled={busy||!ready||!key.trim()}>
          {busy&&!opening?"Connecting…":locked?"Continue":"Connect "+names[choice]}<ArrowRight/>
        </button>}
        {!locked&&enabled&&<>
          <p className="privacy" id="key-info">Citefold holds your key in memory until sign-out or expiry. {names[choice]} receives questions and excerpts. Charges may apply.</p>
          <div className="divider">or</div>
        </>}
        {!locked&&<button className={enabled?"offline":"primary"} type="button" disabled={busy||!ready} onClick={()=>void enter("local")}>
          {opening&&busy?"Opening library…":"Continue with local search"}
        </button>}
        {!locked&&<p className="library-count">No key needed{stats.papers>0&&<> · {stats.papers} papers · {stats.pages.toLocaleString()} pages</>}</p>}
      </form>
    </section>
  </Landing>
}

import {useEffect,useRef,useState} from "react";
import {useInView,useReducedMotion} from "motion/react";
import {localExamples} from "./api";
import {advance,newRun} from "./run";
import {frame} from "./space/Orbit";
import "./workflow.css";

export function Typing({text,interval=34}:{text:string;interval?:number}){
  const reduced=useReducedMotion();
  const [length,show]=useState(0);
  useEffect(()=>{
    if(reduced)return;
    let next=performance.now(),i=0;
    const off=frame(now=>{
      if(now<next||document.hidden)return;
      next=now+interval+(/[,.?!]/.test(text[i]!)?85:0);
      show(++i);
      if(i>=text.length)off();
    });
    return off;
  },[text,interval,reduced]);
  return <span className="typed" aria-label={text}>
    <span aria-hidden>{text}</span>
    <span aria-hidden className={!reduced&&length<text.length?"typing":""}>{reduced?text:text.slice(0,length)}</span>
  </span>;
}

export function useWorkflow(question:string,locked:boolean){
  const host=useRef<HTMLDivElement>(null);
  const visible=useInView(host,{amount:.2,once:true});
  const reduced=useReducedMotion();
  const session=useRef<ReturnType<typeof localExamples>|null>(null);
  useEffect(()=>()=>{
    void session.current?.then(client=>client.close(),()=>undefined);
    session.current=null;
  },[]);
  const [run,setRun]=useState(()=>newRun(question));
  useEffect(()=>{
    setRun(newRun(question));
    if(!visible||locked)return;
    const controller=new AbortController();
    const {signal}=controller;
    async function start(){
      try{
        session.current??=localExamples().catch(error=>{session.current=null;throw error});
        const client=await session.current;
        if(signal.aborted)return;
        for await(const event of client.search(question,signal)){
          if(signal.aborted)return;
          setRun(prev=>advance(prev,event));
          // Let the map finish drawing each incoming lookup before revealing the next.
          if(!reduced&&(event.type==="start"||event.type==="step")){
            await new Promise(resolve=>setTimeout(resolve,event.type==="start"?800:450));
          }
        }
      }catch{
        if(!signal.aborted)setRun(prev=>({...prev,phase:"failed"}));
      }
    }
    const timer=setTimeout(start,reduced?0:question.length*36+250);
    return ()=>{clearTimeout(timer);controller.abort()};
  },[question,visible,locked,reduced]);
  return {host,visible,run:run.question===question?run:newRun(question)};
}

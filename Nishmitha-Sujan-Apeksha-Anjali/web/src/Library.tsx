import {motion} from "motion/react";
import {slidePanel} from "./motion";
import { useState, useEffect, useRef } from "react";
import type { Paper } from "./api";
import { Close } from "./icons";

export function Library({ papers, close, open, busy, onAsk }: {
  papers: Paper[]; close: () => void; open: (id:string) => void; busy: boolean; onAsk: (q:string) => void;
}) {
  const box=useRef<HTMLDialogElement>(null);
  const [q,filter]=useState(""),[selected,pick]=useState<Paper[]>([]);
  useEffect(()=>{box.current?.showModal()},[]);
  const found=papers.filter(p=>[p.short,p.year,p.paper_id,p.title].join(" ").toLowerCase().includes(q.trim().toLowerCase()));
  return <motion.dialog {...slidePanel} className="drawer library" ref={box} aria-label="Paper library" onCancel={e=>{e.preventDefault();close()}}
    onClick={e=>{if(e.target===box.current) close()}}>
    <div>
      <header><h2>Library</h2><button type="button" className="icon" aria-label="Close library" onClick={close}><Close/></button></header>
      <input autoFocus type="search" aria-label="Find a paper" placeholder="Title, year or arXiv ID" value={q} onChange={e=>filter(e.target.value)}/>
      <div className="compare">
        <p aria-live="polite">{selected.length ? selected.map(p=>p.short||p.title).join(" + ") : "Select one paper to ask about memory or two to compare memory retrieval."}</p>
        <button className="ask" type="button" disabled={busy || !selected.length} onClick={()=>{
          const names=selected.map(p=>p.short||p.title);
          onAsk(names.length===1?"What does "+names[0]+" report about memory?":"Compare "+names.join(" and ")+" on memory retrieval.");
        }}>{selected.length===2?"Compare papers":"Ask about a paper"}</button>
      </div>
      <p>{found.length} of {papers.length} papers</p>
      {found.map(p=>{
        const checked=selected.includes(p);
        return <section key={p.paper_id}>
          <label><input type="checkbox" checked={checked} disabled={!checked&&selected.length===2}
            onChange={()=>pick(checked?selected.filter(item=>item!==p):[...selected,p])}/>{p.title}</label>
          <small>{p.year} · {p.pages} pages · {p.paper_id}</small>
          {p.pages>0&&<button onClick={()=>open(p.paper_id)}>Open first page</button>}
        </section>
      })}
    </div>
  </motion.dialog>
}

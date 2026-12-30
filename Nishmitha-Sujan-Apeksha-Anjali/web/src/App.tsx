import { AnimatePresence, MotionConfig, motion } from "motion/react";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { ApiError, type Citation, type Mode, type Paper, ask, getCapabilities, getPaper, getPapers, getRun, stopStream } from "./api";
import { Composer } from "./Composer";
import { Library } from "./Library";
import { Clock, Close, Wordmark, Moon, Sun } from "./icons";
import { entering, fading, rise, slidePanel, switchTheme } from "./motion";
import { PagePane, type Target } from "./PagePane";
import { createPageCache } from "./pageCache";
import { PaperMap } from "./PaperMap";
import { type Run, advance, newRun, shortName, stops } from "./run";
import { accessKey, kept, sessionHistory, setAddress } from "./store";
import { Trip } from "./Trip";

const EXAMPLES: [string, string][] = [
  ["How do Mem0 and MemInsight differ in what they store about a conversation?", "Compares two papers"],
  ["Which embedding model did Voyager use for its skill library?", "One fact"],
  ["What does Mem-alpha train an agent to do, and how is it rewarded?", "Needs a paper that is not here yet"],
];
interface Past { id: string; question: string; at: number }
const THEME = "rpa-theme";
const past = (): Past[] => { try { return JSON.parse(sessionHistory.get() ?? "[]"); } catch { return []; } };
const runInUrl = () => /^#run=([\w-]+)$/.exec(location.hash)?.[1] ?? "";

export function App({provider, model, onExit, initialSearch, initialPage, initialPapers}: {
  initialPage?:Target; initialSearch?:string; initialPapers: Paper[]; provider:string; model:string; onExit:()=>void;
}) {
  const [library, browse]=useState(initialSearch === "" && provider === "local");
  const [papers, setPapers] = useState<Paper[]>(initialPapers), [extra, setExtra] = useState<Record<string, Paper>>({});
  const [question, setQuestion] = useState(initialSearch??""), [mode, setMode] = useState<Mode>("auto");
  const [run, setRun] = useState<Run | null>(null), [target, setTarget] = useState<Target | null>(initialPage??null);
  const [open, setOpen] = useState<Citation | null>(null), [hover, setHover] = useState<Citation | null>(null);
  const [locked, setLocked] = useState(false), [history, setHistory] = useState(false), [notice, setNotice] = useState("");
  const [dark, setDark] = useState(() => (kept.get(THEME) ?? (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light")) === "dark");
  const field = useRef<HTMLTextAreaElement>(null), current = useRef(0), returnTo = useRef<HTMLElement | null>(null);

  const [local, setLocal] = useState(provider === "local");
  const load = useCallback(() => Promise.all([getPapers(), getCapabilities()]).then(([p, capabilities]) => { setLocal(capabilities.local_only); setPapers(p); setLocked(false); setNotice(""); }, (e: ApiError) => e.status === 401 ? setLocked(true) : setNotice(e.message)), []);
  useEffect(() => { void load(); }, [load]);
  const afterDrawer = useRef<(() => void) | null>(null);
  const launched = useRef(false);
  useEffect(() => {
    if (initialSearch && provider === "local" && !launched.current) {
      launched.current = true;
      void start(initialSearch);
    }
  }, [initialSearch, provider]);
  useLayoutEffect(() => { document.documentElement.dataset.theme = dark ? "dark" : "light"; }, [dark]);
  useEffect(() => {
    const show = () => { const id = runInUrl(); if (id) void reopen(id); else { current.current++; setRun(null); close(); } };
    if (runInUrl()) show();
    addEventListener("hashchange", show);
    return () => removeEventListener("hashchange", show);
  }, []);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === "/" && !(e.target instanceof HTMLTextAreaElement || e.target instanceof HTMLInputElement)) { e.preventDefault(); field.current?.focus(); }
    };
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  }, []);

  const known = useMemo(() => new Map(papers.map(p => [p.paper_id, p])), [papers]);
  const route = useMemo(() => stops(run?.steps ?? []), [run?.steps]);
  // Papers from arXiv join the map when they are found, and get their pages once they have been opened.
  const visitors = useMemo(() => {
    const ids = [...new Set(route.flatMap(s => s.hits.map(h => h.paper)))].filter(id => papers.length && !known.has(id));
    return ids.map(id => extra[id] ?? { paper_id: id, short: "", title: titleOf(run, id) || `arXiv ${id}`, year: "", url: `https://arxiv.org/abs/${id}`, pages: 0, sections: [] });
  }, [route, known, extra, papers.length, run]);
  const opened = route.filter(s => s.page > 0 && !known.has(s.paper)).map(s => s.paper).join(" ");
  useEffect(() => {
    for (const id of new Set(opened.split(" ").filter(id => id && !extra[id]))) getPaper(id).then(p => setExtra(x => ({ ...x, [id]: { ...p, title: titleOf(run, id) || p.title || `arXiv ${id}` } })), () => undefined);
  }, [opened]);
  const name = useCallback((id: string) => { const p = known.get(id) ?? visitors.find(v => v.paper_id === id); return p ? shortName(p) : id; }, [known, visitors]);

  const close = useCallback(() => { setTarget(null); setOpen(null); returnTo.current?.focus({ preventScroll: true }); returnTo.current = null; }, []);
  function show(paper: string, page: number, quote = "", cite: Citation | null = null) {
    returnTo.current ??= document.activeElement as HTMLElement | null;
    setOpen(cite);
    setTarget({ paper, page, quote, name: name(paper) });
  }

  async function start(q = question.trim()) {
    if (!q || run?.phase === "running") return;
    const mine = ++current.current;
    setQuestion(""); setTarget(null); setOpen(null); setHistory(false);
    if (location.hash) setAddress("");
    scrollTo({ top: 0, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" });
    let r = newRun(q);
    setRun(r);
    try {
      for await (const event of ask(q, mode)) {
        if (mine !== current.current) return;
        r = advance(r, event);
        setRun(r);
        if (event.type === "result") {
          const id = event.result.run_id;
          const replay = import.meta.env.VITE_HOSTED === "true" ? {question:q,steps:r.steps,result:event.result,error:""} : undefined;
          sessionHistory.set(JSON.stringify([{ id, question: q, at: Date.now(), replay }, ...past()].slice(0, 30)));
          setAddress(`#run=${id}`);
        }
      }
    } catch (e) {
      if (mine !== current.current) return;
      if (e instanceof DOMException && e.name === "AbortError") { setRun(advance(r,{type:"stopped"})); return; }
      if (e instanceof ApiError && e.status === 401) { setLocked(true); setRun(null); setQuestion(q); return; }
      setRun({ ...r, live: null, phase: "failed", error: e instanceof Error ? e.message : "Something went wrong. Ask again." });
    }
  }
  async function reopen(id: string) {
    const mine = ++current.current;
    try {
      const t = await getRun(id);
      if (mine !== current.current) return;
      close(); setHistory(false);
      setRun({ ...newRun(t.question), steps: t.steps, result: t.result, phase: t.result ? "done" : "failed", error: t.error || "This question was not finished." });
      scrollTo({ top: 0, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" });
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) setLocked(true);
      else if (mine !== current.current) return;
      else if (!(e instanceof ApiError) || e.status !== 404) setNotice("Could not load that question. Your history is still saved.");
      else { sessionHistory.set(JSON.stringify(past().filter(p => p.id !== id))); setNotice("That question is no longer stored on the server."); }
    }
  }
  function home() { if (run?.phase === "running") void stopStream(run.streamId); current.current++; setRun(null); close(); setAddress(""); requestAnimationFrame(() => field.current?.focus()); }
  function mention(p: Paper) {
    const text = p.short || p.title;
    setQuestion(q => (q && !/\s$/.test(q) ? `${q} ` : q) + `${text} `);
    field.current?.focus();
  }

  const cites = run?.result?.answer.citations ?? [], pointed = hover ?? open;
  const [pages] = useState(createPageCache);
  useEffect(() => () => pages.clear(), [pages]);
  useEffect(() => {
    const quotes = run?.result?.answer.citations;
    if (!quotes || (navigator as Navigator & { connection?: { saveData?: boolean } }).connection?.saveData) return;
    let cancelled = false;
    // Keep hosted citation prefetch bounded when a search returns many matches.
    const hosted = import.meta.env.VITE_HOSTED === "true";
    const queue = quotes.filter(c => c.verified && c.page > 0).slice(0, hosted ? 12 : 3);
    async function warm() {
      while (!cancelled) {
        const c = queue.shift();
        if (!c) return;
        await pages.load(c.paper_id, c.page, c.quote).catch(() => undefined);
      }
    }
    void warm();
    if (hosted) void warm();
    return () => { cancelled = true; };
  }, [pages, run?.result]);
  function pointAt(c: Citation | null) {
    setHover(c);
    if (c?.verified && c.page > 0) void pages.load(c.paper_id, c.page, c.quote);
  }
  const composer = <Composer local={local} value={question} onChange={setQuestion} mode={mode} onMode={setMode} papers={papers} onAsk={() => void start()} busy={run?.phase === "running"} compact={!!run} field={field} />;
  return (
    <MotionConfig reducedMotion="user">
      <header className="bar">
        <button type="button" className="brand" onClick={home}><Wordmark/><span className="sr">, start again</span></button>
        <nav>
          <button className="tool browse" onClick={()=>browse(true)} aria-expanded={library}>Library</button>
          <button className="tool session-exit" title={model} onClick={() => {if(run?.phase==="running")void stopStream(run.streamId); current.current++; onExit();}}><b>{provider === "groq" ? "Groq" : provider === "gemini" ? "Gemini" : "Local"}</b> Sign out</button>
          <button type="button" className="tool" aria-label="History" aria-expanded={history} onClick={() => setHistory(!history)}><Clock /><span>History</span></button>
          <button type="button" className="tool" aria-label={dark ? "Use the light theme" : "Use the dark theme"}
            onClick={event => switchTheme(event.currentTarget, () => {
              kept.set(THEME, dark ? "light" : "dark");
              setDark(!dark);
            })}>{dark ? <Sun /> : <Moon />}</button>
        </nav>
      </header>

      <main className={run ? "stage asked" : "stage"}>
        <div className="side">
          <AnimatePresence mode="popLayout" initial={false}>
            {run ? (
              <motion.div key={run.began} initial={{ opacity: 0 }} animate={{ opacity: 1, transition: { ...fading, delay: 0.07 } }} exit={{ opacity: 0, transition: { ...fading, duration: 0.1 } }}>
                <Trip run={run} name={name} open={open} onHover={pointAt} onCite={c => (c.page ? show(c.paper_id, c.page, c.verified ? c.quote : "", c) : undefined)}
                  onStop={() => void stopStream(run.streamId)} onRetry={() => void start(run.question)} />
              </motion.div>
            ) : (
              <motion.div key="home" className="hello" exit={{ opacity: 0, transition: { ...fading, duration: 0.15 } }}>
                <motion.h1 {...rise()}>Ask the papers</motion.h1>
                <motion.p {...rise(0.06)} className={local ? undefined : "tagline"}>{local ? "Search the downloaded papers and open each matching passage on its original page." : "Citefold takes you back to the sentence."}</motion.p>
              </motion.div>
            )}
          </AnimatePresence>
          <div className={run ? "dock" : ""}>{composer}</div>
          {!run && (
            <motion.ul className="examples" {...rise(0.14)}>
              {(local ? [...EXAMPLES.slice(0, 2), ["How does MemGPT manage virtual context?", "Find a passage"]] : EXAMPLES).map(([q, why]) => <li key={q}><button type="button" onClick={() => void start(q)}><span>{q}</span><small>{why}</small></button></li>)}
            </motion.ul>
          )}
          {notice && <p className="notice bad" role="alert">{notice}</p>}
        </div>

        <aside className="ground" data-page={!!target || undefined}>
          <div className="map-frame" inert={!!target}>
            <PaperMap papers={papers} visitors={visitors} stops={route} citations={cites} live={run?.live ?? null} focus={pointed ? `${pointed.paper_id}/${pointed.page}` : null}
              onPage={(p, n) => show(p, n)} onName={mention} />
            <Legend papers={papers} asked={route.length > 0} quoted={cites.some(c => c.verified)} />
          </div>
          <AnimatePresence>
            {target && (
              <motion.div className="pane-wrap" {...slidePanel} animate={{ x: 0, opacity: 1, transition: { ...entering, duration: 0.24 } }}>
                <PagePane load={pages.load} target={target} onClose={close} onMove={page => setTarget({ ...target, page, quote: "" })} />
              </motion.div>
            )}
          </AnimatePresence>
        </aside>
      </main>

      <AnimatePresence onExitComplete={()=>{
        const restore=afterDrawer.current;
        afterDrawer.current=null;
        if(restore)requestAnimationFrame(restore);
      }}>
        {library&&<Library key="library" papers={papers} close={()=>browse(false)} open={id=>{afterDrawer.current=()=>show(id,1);browse(false)}} busy={run?.phase === "running"}
          onAsk={q=>{afterDrawer.current=()=>void start(q);browse(false)}}/>}
        {history && <History key="history" onClose={() => setHistory(false)} onPick={id => { if (runInUrl() === id) void reopen(id); else location.hash = `run=${id}`; }} />}
        {locked && <KeyGate key="gate" onKey={async key => { accessKey.set(key); await load(); }} />}
      </AnimatePresence>
    </MotionConfig>
  );
}

function titleOf(run: Run | null, id: string) {
  return run?.steps.flatMap(s => s.output.passages ?? []).find(h => h.paper === id && h.title)?.title ?? "";
}

function Legend({ papers, asked, quoted }: { papers: Paper[]; asked: boolean; quoted: boolean }) {
  if (!papers.length) return null;
  const pages = papers.reduce((n, p) => n + p.pages, 0);
  return (
    <p className="legend">
      {asked ? <><i className="cell seen" />Read<i className="cell quoted" data-off={!quoted || undefined} />Quoted</> : <>{papers.length} papers, {pages} pages. Each cell is a page.</>}
    </p>
  );
}

function History({ onClose, onPick }: { onClose: () => void; onPick: (id: string) => void }) {
  const items = past(), box = useRef<HTMLDialogElement>(null);
  useEffect(() => box.current?.showModal(), []);
  return (
    <motion.dialog ref={box} className="drawer" aria-label="History" onCancel={e => { e.preventDefault(); onClose(); }} onClick={e => { if (e.target === box.current) onClose(); }}
      {...slidePanel}>
      <div>
        <header><h2>History</h2><button type="button" className="icon" onClick={onClose} aria-label="Close history"><Close /></button></header>
        {items.length ? <ul>{items.map(p => <li key={p.id}><button type="button" onClick={() => onPick(p.id)}><span>{p.question}</span><small>{new Date(p.at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}</small></button></li>)}</ul>
          : <p>Questions you ask in this browser are listed here.</p>}
      </div>
    </motion.dialog>
  );
}

function KeyGate({ onKey }: { onKey: (key: string) => Promise<void> }) {
  const box = useRef<HTMLDialogElement>(null), [key, set] = useState(""), [tried, setTried] = useState(false);
  useEffect(() => box.current?.showModal(), []);
  return (
    <motion.dialog ref={box} className="gate" onCancel={e => e.preventDefault()} initial={{ opacity: 0, y: 24 }} animate={{ opacity: 1, y: 0, transition: entering }} exit={{ opacity: 0, transition: fading }}>
      <form onSubmit={async e => { e.preventDefault(); await onKey(key.trim()); setTried(true); }}>
        <h2>This server needs a key</h2>
        <p>Ask whoever runs it for an access key. It is kept until you close this tab.</p>
        <label>Access key<input type="password" autoComplete="off" autoFocus value={key} onChange={e => set(e.target.value)} aria-invalid={tried || undefined} /></label>
        {tried && <em role="alert">That key was not accepted. Check it and try again.</em>}
        <button className="ask" disabled={!key.trim()}>Continue</button>
      </form>
    </motion.dialog>
  );
}

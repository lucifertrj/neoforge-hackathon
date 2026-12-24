import { AnimatePresence, MotionConfig, motion } from "motion/react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, type Citation, type Mode, type Paper, ask, getPaper, getPapers, getRun, stopStream } from "./api";
import { Composer } from "./Composer";
import { Clock, Close, Logo, Moon, Sun } from "./icons";
import { dismissing, entering, fading, rise } from "./motion";
import { PagePane, type Target } from "./PagePane";
import { PaperMap } from "./PaperMap";
import { type Run, advance, newRun, shortName, stops } from "./run";
import { accessKey, kept, setAddress } from "./store";
import { Trip } from "./Trip";

const EXAMPLES: [string, string][] = [
  ["How do Mem0 and MemInsight differ in what they store about a conversation?", "Compares two papers"],
  ["Which embedding model did Voyager use for its skill library?", "One fact"],
  ["What does Mem-alpha train an agent to do, and how is it rewarded?", "Needs a paper that is not here yet"],
];
interface Past { id: string; question: string; at: number }
const PAST = "rpa-past", THEME = "rpa-theme";
const past = (): Past[] => { try { return JSON.parse(kept.get(PAST) ?? "[]"); } catch { return []; } };
const runInUrl = () => /^#run=([\w-]+)$/.exec(location.hash)?.[1] ?? "";

export function App() {
  const [papers, setPapers] = useState<Paper[]>([]), [extra, setExtra] = useState<Record<string, Paper>>({});
  const [question, setQuestion] = useState(""), [mode, setMode] = useState<Mode>("auto");
  const [run, setRun] = useState<Run | null>(null), [target, setTarget] = useState<Target | null>(null);
  const [open, setOpen] = useState<Citation | null>(null), [hover, setHover] = useState<Citation | null>(null);
  const [locked, setLocked] = useState(false), [history, setHistory] = useState(false), [notice, setNotice] = useState("");
  const [dark, setDark] = useState(() => (kept.get(THEME) ?? (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light")) === "dark");
  const field = useRef<HTMLTextAreaElement>(null), current = useRef(0), returnTo = useRef<HTMLElement | null>(null);

  const load = useCallback(() => getPapers().then(p => { setPapers(p); setLocked(false); setNotice(""); }, (e: ApiError) => e.status === 401 ? setLocked(true) : setNotice(e.message)), []);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => { document.documentElement.dataset.theme = dark ? "dark" : "light"; }, [dark]);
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
    if (!q) return;
    const mine = ++current.current;
    setQuestion(""); setTarget(null); setOpen(null); setHistory(false);
    if (location.hash) setAddress("");
    scrollTo({ top: 0 });
    let r = newRun(q);
    setRun(r);
    try {
      for await (const event of ask(q, mode)) {
        if (mine !== current.current) return;
        r = advance(r, event);
        setRun(r);
        if (event.type === "result") {
          const id = event.result.run_id;
          kept.set(PAST, JSON.stringify([{ id, question: q, at: Date.now() }, ...past()].slice(0, 30)));
          setAddress(`#run=${id}`);
        }
      }
    } catch (e) {
      if (mine !== current.current) return;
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
      scrollTo({ top: 0 });
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) setLocked(true);
      else { kept.set(PAST, JSON.stringify(past().filter(p => p.id !== id))); setNotice("That question is no longer stored on the server."); }
    }
  }
  function home() { if (run?.phase === "running") void stopStream(run.streamId); current.current++; setRun(null); close(); setAddress(""); requestAnimationFrame(() => field.current?.focus()); }
  function mention(p: Paper) {
    const text = p.short || p.title;
    setQuestion(q => (q && !/\s$/.test(q) ? `${q} ` : q) + `${text} `);
    field.current?.focus();
  }

  const cites = run?.result?.answer.citations ?? [], pointed = hover ?? open;
  const composer = <Composer value={question} onChange={setQuestion} mode={mode} onMode={setMode} papers={papers} onAsk={() => void start()} busy={run?.phase === "running"} compact={!!run} field={field} />;
  return (
    <MotionConfig reducedMotion="user">
      <header className="bar">
        <button type="button" className="brand" onClick={home}><Logo /><span>RPA</span><span className="sr">, start again</span></button>
        <nav>
          <button type="button" className="tool" aria-expanded={history} onClick={() => setHistory(!history)}><Clock /><span>History</span></button>
          <button type="button" className="tool" aria-label={dark ? "Use the light theme" : "Use the dark theme"} onClick={() => { kept.set(THEME, dark ? "light" : "dark"); setDark(!dark); }}>{dark ? <Sun /> : <Moon />}</button>
        </nav>
      </header>

      <main className={run ? "stage asked" : "stage"}>
        <div className="side">
          <AnimatePresence mode="popLayout" initial={false}>
            {run ? (
              <motion.div key="trip" initial={{ opacity: 0 }} animate={{ opacity: 1, transition: { ...fading, delay: 0.15 } }} exit={{ opacity: 0, transition: { ...fading, duration: 0.1 } }}>
                <Trip run={run} name={name} open={open} onHover={setHover} onCite={c => (c.page ? show(c.paper_id, c.page, c.verified ? c.quote : "", c) : undefined)}
                  onStop={() => void stopStream(run.streamId)} onRetry={() => void start(run.question)} />
              </motion.div>
            ) : (
              <motion.div key="home" className="hello" exit={{ opacity: 0, transition: { ...fading, duration: 0.15 } }}>
                <motion.h1 {...rise()}>Ask the papers</motion.h1>
                <motion.p {...rise(0.06)}>RPA works out where to look, answers, and shows you the words on the page.</motion.p>
              </motion.div>
            )}
          </AnimatePresence>
          <div className={run ? "dock" : ""}>{composer}</div>
          {!run && (
            <motion.ul className="examples" {...rise(0.14)}>
              {EXAMPLES.map(([q, why]) => <li key={q}><button type="button" onClick={() => void start(q)}><span>{q}</span><small>{why}</small></button></li>)}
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
              <motion.div className="pane-wrap" initial={{ x: "102%" }} animate={{ x: 0, transition: entering }} exit={{ x: "102%", transition: { ...dismissing, duration: 0.25 } }}>
                <PagePane target={target} onClose={close} onMove={page => setTarget({ ...target, page, quote: "" })} />
              </motion.div>
            )}
          </AnimatePresence>
        </aside>
      </main>

      <AnimatePresence>
        {history && <History onClose={() => setHistory(false)} onPick={id => { if (runInUrl() === id) void reopen(id); else location.hash = `run=${id}`; }} />}
        {locked && <KeyGate onKey={async key => { accessKey.set(key); await load(); }} />}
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
      initial={{ x: "100%" }} animate={{ x: 0, transition: entering }} exit={{ x: "100%", transition: { ...dismissing, duration: 0.25 } }}>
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

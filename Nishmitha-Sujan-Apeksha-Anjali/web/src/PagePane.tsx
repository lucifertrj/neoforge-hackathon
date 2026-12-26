import { motion } from "motion/react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { ApiError, type PageView } from "./api";
import { ArrowLeft, ArrowRight, Close, Out } from "./icons";
import { entering, fading } from "./motion";

export interface Target { paper: string; page: number; quote: string; name: string }

/** The real page of the paper, with the quote marked on it. */
export function PagePane({ target, load, onMove, onClose }: { target: Target; load: (paper: string, page: number, quote: string) => Promise<PageView>; onMove: (page: number) => void; onClose: () => void }) {
  const [loaded, setLoaded] = useState<{source:Target; page:PageView} | null>(null);
  const view = loaded?.source.paper === target.paper ? loaded.page : null;
  const [problem, setProblem] = useState("");
  const pending = !problem && loaded?.source !== target;
  const scroller = useRef<HTMLDivElement>(null), closer = useRef<HTMLButtonElement>(null);

  useEffect(() => closer.current?.focus({ preventScroll: true }), []);
  useEffect(() => {
    let current = true;
    setProblem("");
    load(target.paper, target.page, target.quote).then(page => {
      if (current) setLoaded({source:target,page});
    }).catch((e: unknown) => {
      if (!current) return;
      setLoaded(null);
      setProblem(e instanceof ApiError && e.status === 404 ? "This page is not stored here. Open the paper on arXiv to read it." : e instanceof Error ? e.message : "The page could not be shown.");
    });
    return () => { current = false; };
  }, [target, load]);
  useLayoutEffect(() => {
    const el = scroller.current, first = view?.marks[0];
    if (!el || !view) return;
    const left = Math.min(...view.marks.map(m => m[0])) * el.scrollWidth, right = Math.max(...view.marks.map(m => m[0] + m[2])) * el.scrollWidth;
    const fits = right - left < el.clientWidth - 40;
    el.scrollTo({
      top: first ? first[1] * el.scrollHeight - el.clientHeight * 0.35 : 0,
      left: !first ? 0 : fits ? (left + right - el.clientWidth) / 2 : left - 20,
      behavior: "instant",
    });
  }, [view]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (document.querySelector("dialog[open]") || e.target instanceof HTMLTextAreaElement || e.target instanceof HTMLInputElement) return;
      if (e.key === "Escape") onClose();
      if (pending) return;
      const current = view?.page ?? target.page;
      if (e.key === "ArrowLeft" && current > 1) onMove(current - 1);
      if (e.key === "ArrowRight" && view && view.page < view.pages) onMove(view.page + 1);
    };
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  }, [pending, view, target.page, onMove, onClose]);

  const page = view?.page ?? target.page;
  return (
    <section className="pane" aria-label={`${target.name}, page ${page}`}>
      <header>
        <div><b>{target.name}</b><span>Page {page}{view && ` of ${view.pages}`}</span></div>
        <button type="button" className="icon" disabled={pending || page <= 1} onClick={() => onMove(page - 1)} aria-label="Previous page"><ArrowLeft /></button>
        <button type="button" className="icon" disabled={pending || !view || page >= view.pages} onClick={() => onMove(page + 1)} aria-label="Next page"><ArrowRight /></button>
        <a className="icon" href={`https://arxiv.org/pdf/${target.paper}#page=${page}`} target="_blank" rel="noopener" aria-label="Open the PDF on arXiv"><Out /></a>
        <button type="button" className="icon" ref={closer} onClick={onClose} aria-label="Close the page and show the map"><Close /></button>
      </header>
      <div className="pane-scroll" aria-busy={pending} ref={scroller} tabIndex={0} role="region" aria-label="The page">
        {problem ? <p className="pane-problem">{problem}</p> : !view ? (
          import.meta.env.VITE_HOSTED === "true" && page === 1
            ? <div className="sheet"><img src={`./covers/${encodeURIComponent(target.paper)}.webp`} alt="" /></div>
            : <div className="sheet waiting" role="status">Opening page {page}…</div>
        ) : (
          <motion.div key={`${target.paper}/${view.page}`} className="sheet" style={{ aspectRatio: `${view.width} / ${view.height}` }} initial={import.meta.env.VITE_HOSTED === "true" && view.page === 1 ? false : { opacity: 0 }} animate={{ opacity: 1 }} transition={{ ...fading, duration: 0.12 }}>
            <img src={view.image} alt={`Page ${view.page} of ${target.name}`} />
            {view.marks.map(([x, y, w, h], i) => (
              <motion.span key={`${loaded?.source.quote}${i}`} className="mark" style={{ left: `${x * 100}%`, top: `${y * 100}%`, width: `${w * 100}%`, height: `${h * 100}%` }}
                initial={{ scaleX: 0 }} animate={{ scaleX: 1 }} transition={{ ...entering, delay: 0.25 + i * 0.12 }} />
            ))}
          </motion.div>
        )}
      </div>
      {view && !pending && target.quote && !view.marks.length && <p className="pane-note">The quote is on this page, but its exact place could not be marked.</p>}
    </section>
  );
}

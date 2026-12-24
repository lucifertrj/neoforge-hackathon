import { motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { ApiError, type PageView, getPage } from "./api";
import { ArrowLeft, ArrowRight, Close, Out } from "./icons";
import { entering, fading } from "./motion";

export interface Target { paper: string; page: number; quote: string; name: string }

/** The real page of the paper, with the quote marked on it. */
export function PagePane({ target, onMove, onClose }: { target: Target; onMove: (page: number) => void; onClose: () => void }) {
  const [view, setView] = useState<PageView | null>(null);
  const [problem, setProblem] = useState("");
  const scroller = useRef<HTMLDivElement>(null), closer = useRef<HTMLButtonElement>(null);

  useEffect(() => closer.current?.focus({ preventScroll: true }), []);
  useEffect(() => {
    const stop = new AbortController();
    setProblem("");
    getPage(target.paper, target.page, target.quote, stop.signal).then(setView, (e: unknown) => {
      if (stop.signal.aborted) return;
      setView(null);
      setProblem(e instanceof ApiError && e.status === 404 ? "This page is not stored here. Open the paper on arXiv to read it." : e instanceof Error ? e.message : "The page could not be shown.");
    });
    return () => stop.abort();
  }, [target]);
  useEffect(() => {
    const el = scroller.current, first = view?.marks[0];
    if (!el || !view) return;
    const left = Math.min(...view.marks.map(m => m[0])) * el.scrollWidth, right = Math.max(...view.marks.map(m => m[0] + m[2])) * el.scrollWidth;
    const fits = right - left < el.clientWidth - 40;
    el.scrollTo({
      top: first ? first[1] * el.scrollHeight - el.clientHeight * 0.35 : 0,
      left: !first ? 0 : fits ? (left + right - el.clientWidth) / 2 : left - 20,
      behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth",
    });
  }, [view]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLTextAreaElement || e.target instanceof HTMLInputElement) return;
      if (e.key === "Escape") onClose();
      if (e.key === "ArrowLeft" && view && view.page > 1) onMove(view.page - 1);
      if (e.key === "ArrowRight" && view && view.page < view.pages) onMove(view.page + 1);
    };
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  }, [view, onMove, onClose]);

  const page = view?.page ?? target.page;
  return (
    <section className="pane" aria-label={`${target.name}, page ${page}`}>
      <header>
        <div><b>{target.name}</b><span>Page {page}{view && ` of ${view.pages}`}</span></div>
        <button type="button" className="icon" disabled={page <= 1} onClick={() => onMove(page - 1)} aria-label="Previous page"><ArrowLeft /></button>
        <button type="button" className="icon" disabled={!view || page >= view.pages} onClick={() => onMove(page + 1)} aria-label="Next page"><ArrowRight /></button>
        <a className="icon" href={`https://arxiv.org/pdf/${target.paper}#page=${page}`} target="_blank" rel="noopener" aria-label="Open the PDF on arXiv"><Out /></a>
        <button type="button" className="icon" ref={closer} onClick={onClose} aria-label="Close the page and show the map"><Close /></button>
      </header>
      <div className="pane-scroll" ref={scroller} tabIndex={0} role="region" aria-label="The page">
        {problem ? <p className="pane-problem">{problem}</p> : !view ? <div className="sheet waiting" /> : (
          <motion.div key={`${target.paper}/${view.page}`} className="sheet" style={{ aspectRatio: `${view.width} / ${view.height}` }} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={fading}>
            <img src={view.image} alt={`Page ${view.page} of ${target.name}`} />
            {view.marks.map(([x, y, w, h], i) => (
              <motion.span key={`${target.quote}${i}`} className="mark" style={{ left: `${x * 100}%`, top: `${y * 100}%`, width: `${w * 100}%`, height: `${h * 100}%` }}
                initial={{ scaleX: 0 }} animate={{ scaleX: 1 }} transition={{ ...entering, delay: 0.25 + i * 0.12 }} />
            ))}
          </motion.div>
        )}
      </div>
      {view && target.quote && !view.marks.length && <p className="pane-note">The quote is on this page, but its exact place could not be marked.</p>}
    </section>
  );
}

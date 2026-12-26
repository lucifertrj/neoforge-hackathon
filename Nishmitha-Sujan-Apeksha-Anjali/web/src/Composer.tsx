import { motion } from "motion/react";
import { type FormEvent, type KeyboardEvent, type RefObject, useMemo, useState } from "react";
import type { Mode, Paper } from "./api";
import { ArrowRight } from "./icons";
import { moving } from "./motion";

const MODES: { value: Mode; label: string; note: string }[] = [
  { value: "auto", label: "Auto", note: import.meta.env.VITE_HOSTED === "true" ? "Search more passages for comparisons and longer questions" : "Easy questions get one search, harder ones the full search" },
  { value: "rag", label: "One quick search", note: "Fastest and cheapest. Good for a single fact" },
  { value: "agent", label: "Full search", note: import.meta.env.VITE_HOSTED === "true" ? "Check up to ten passages across the library" : "Up to five lookups, including new papers on arXiv" },
];

interface Props {
  local: boolean;
  value: string; onChange: (v: string) => void; mode: Mode; onMode: (m: Mode) => void; papers: Paper[];
  onAsk: () => void; busy: boolean; compact: boolean; field: RefObject<HTMLTextAreaElement | null>;
}

/** Laid out like booking a ride: what you want at the top, where to look below, one line between them. */
export function Composer({ local, value, onChange, mode, onMode, papers, onAsk, busy, compact, field }: Props) {
  const [caret, setCaret] = useState(0), [pick, setPick] = useState(0), [closed, setClosed] = useState(-1);
  const typed = /(?:^|\s)@([\w-]*(?: [\w-]*)?)$/.exec(value.slice(0, caret));
  const from = typed ? caret - typed[1]!.length - 1 : -1;
  const options = useMemo(() => {
    if (!typed || closed === from) return [];
    const q = typed[1]!.toLowerCase();
    const rank = (p: Paper) => (p.short.toLowerCase().startsWith(q) ? 0 : p.short.toLowerCase().includes(q) ? 1 : p.title.toLowerCase().includes(q) ? 2 : 3);
    return papers.filter(p => rank(p) < 3).sort((a, b) => rank(a) - rank(b)).slice(0, 6);
  }, [typed?.[1], papers, closed, from]);
  const chosen = Math.min(pick, options.length - 1);

  function insert(p: Paper) {
    const name = p.short || p.title, next = `${value.slice(0, from)}${name} ${value.slice(caret)}`, end = from + name.length + 1;
    onChange(next);
    setCaret(end);
    requestAnimationFrame(() => { field.current?.focus(); field.current?.setSelectionRange(end, end); });
  }
  function key(e: KeyboardEvent) {
    if (e.nativeEvent.isComposing) return;
    if (options.length) {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); return setPick((chosen + (e.key === "ArrowDown" ? 1 : options.length - 1)) % options.length); }
      if (e.key === "Enter" || e.key === "Tab") { e.preventDefault(); return insert(options[chosen]!); }
      if (e.key === "Escape") { e.stopPropagation(); return setClosed(from); }
    }
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); }
  }
  const submit = (e?: FormEvent) => {
    e?.preventDefault();
    if (busy) return;
    if (!value.trim()) { field.current?.focus(); return; }
    if (matchMedia("(pointer: coarse)").matches) field.current?.blur();
    onAsk();
  };

  return (
    <motion.form layout="position" transition={moving} className={compact ? "composer compact" : "composer"} onSubmit={submit}>
      <div className="leg from">
        <span className="pin round" aria-hidden="true" />
        <textarea ref={field} id="question" value={value} maxLength={2000} rows={1} aria-label="Your question" placeholder={compact ? "Ask another question" : "What do you want to know?"}
          aria-autocomplete="list" aria-controls={options.length ? "mentions" : undefined} aria-activedescendant={options.length ? `mention-${chosen}` : undefined}
          onChange={e => { onChange(e.target.value); setCaret(e.target.selectionStart); setPick(0); setClosed(-1); }}
          onSelect={e => setCaret(e.currentTarget.selectionStart)} onKeyDown={key} />
        {compact && <button className="go" disabled={busy} aria-label="Ask"><ArrowRight /></button>}
        {options.length > 0 && (
          <ul className="mentions" id="mentions" role="listbox" aria-label="Papers">
            {options.map((p, i) => (
              <li key={p.paper_id} id={`mention-${i}`} role="option" aria-selected={i === chosen} onPointerDown={e => { e.preventDefault(); insert(p); }} onPointerMove={() => setPick(i)}>
                <b>{p.short}</b><span>{p.title.replace(/^[^:]*: /, "")}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
      <fieldset className="leg to">
        <legend className="sr">Where to look</legend>
        <span className="pin square" aria-hidden="true" />
        <div className="modes">
          {local ? <span>Local library</span> : MODES.map(m => (
            <label key={m.value} title={m.note}>
              <input type="radio" name="mode" value={m.value} checked={mode === m.value} onChange={() => onMode(m.value)} />
              {mode === m.value && <motion.span key={compact ? "small" : "large"} layoutId={compact ? "mode-small" : "mode"} className="chosen" transition={{ ...moving, duration: 0.35 }} />}
              <span>{m.label}</span>
            </label>
          ))}
        </div>
      </fieldset>
      {!compact && (
        <div className="ask-row">
          <button className="ask" disabled={busy}>Ask<ArrowRight /></button>
          <p>{local ? "Verified excerpts from your PDFs. No model calls." : MODES.find(m => m.value === mode)!.note}</p>
        </div>
      )}
    </motion.form>
  );
}

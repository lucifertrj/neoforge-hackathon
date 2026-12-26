import { AnimatePresence, motion } from "motion/react";
import { useEffect, useMemo, useRef, useState } from "react";
import type { Citation, Paper, Step } from "./api";
import { entering, fading, moving } from "./motion";
import { type Point, path, street } from "./route";
import { type Stop, plural, shortName } from "./run";

interface Props {
  papers: Paper[]; visitors: Paper[]; stops: Stop[]; citations: Citation[]; live: Step | null; focus: string | null;
  onPage: (paper: string, page: number) => void; onName: (paper: Paper) => void;
}

const TOP = 14;

/** Every page of every paper, one cell each, with the route the assistant took through them. */
export function PaperMap({ papers, visitors, stops, citations, live, focus, onPage, onName }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  const [hover, setHover] = useState<{ paper: Paper; page: number; x: number; y: number } | null>(null);
  useEffect(() => {
    const el = box.current!;
    const watch = new ResizeObserver(() => setSize({ w: el.clientWidth, h: el.clientHeight }));
    watch.observe(el);
    return () => watch.disconnect();
  }, []);

  // On a phone the map is a strip: there it shows only the papers the route went through.
  const strip = size.h > 0 && size.h < 260;
  const home = useMemo(() => {
    const met = new Set(stops.flatMap(s => s.hits.map(h => h.paper)));
    return strip && met.size ? papers.filter(p => met.has(p.paper_id)) : papers;
  }, [papers, stops, strip]);
  const rows = useMemo(() => [...home, ...visitors], [home, visitors]);
  const tiny = strip && rows.length > 9;
  const most = Math.max(1, ...rows.map(p => p.pages));
  const label = tiny ? 0 : size.w < 480 ? 112 : 172;
  const pitch = Math.max(4, Math.min(16, (size.w - label - 14) / most));
  const room = (size.h - TOP * 2 - (visitors.length ? 26 : 0)) / Math.max(rows.length, 1);
  const rowH = tiny ? Math.max(5, room) : Math.max(20, Math.min(30, room));
  const gap = pitch > 8 ? 2 : 1, cellH = tiny ? rowH - 2 : Math.min(rowH - 8, 18);
  const top = (r: number) => TOP + r * rowH + (r >= home.length ? 26 : 0);
  const height = top(rows.length) + TOP;

  const at = useMemo(() => new Map(rows.map((p, i) => [p.paper_id, i])), [rows]);
  const seen = useMemo(() => new Set(stops.flatMap(s => s.hits.map(h => `${h.paper}/${h.page}`))), [stops]);
  const quoted = useMemo(() => new Set(citations.filter(c => c.verified).map(c => `${c.paper_id}/${c.page}`)), [citations]);
  const place = (paper: string, page: number): Point | null => {
    const r = at.get(paper);
    return r === undefined ? null : { x: label + (Math.max(page, 1) - 0.5) * pitch, y: top(r) + rowH / 2 };
  };
  const placed = stops.flatMap(s => { const p = place(s.paper, s.page); return p ? [{ ...s, ...p }] : []; });
  const legs = placed.slice(1).map((s, i) => path(street(placed[i]!, s, rowH), 6));
  const reading = live?.name === "read_section" ? String(live.input.paper_id ?? "") : "";
  const busy = seen.size > 0;

  function under(e: React.PointerEvent | React.MouseEvent) {
    const r = box.current!.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top + box.current!.scrollTop;
    const row = rows.findIndex((_, i) => y >= top(i) && y < top(i) + rowH), paper = rows[row], page = Math.floor((x - label) / pitch) + 1;
    return paper && page >= 1 && page <= paper.pages ? { paper, page, x: label + (page - 0.5) * pitch, y: top(row) } : null;
  }

  return (
    <div className="map" ref={box} data-searching={live?.name === "search_index" || undefined}>
      {size.w > 0 && (
        <div className="map-sheet" style={{ height }} onPointerMove={e => setHover(under(e))} onPointerLeave={() => setHover(null)}
          onClick={e => { const u = under(e); if (u) onPage(u.paper.paper_id, u.page); }}>
          {!tiny && rows.map((p, r) => {
            const lit = stops.some(s => s.hits.some(h => h.paper === p.paper_id)) || reading === p.paper_id;
            return (
              <button key={p.paper_id} type="button" className="map-name" data-lit={lit || undefined} data-dim={(busy && !lit) || undefined}
                style={{ top: top(r), height: rowH, width: label - 12 }} title={p.title}
                onClick={e => { e.stopPropagation(); onName(p); }}>
                {shortName(p)}<span className="sr">, {plural(p.pages, "page")}. Ask about this paper.</span>
              </button>
            );
          })}
          {visitors.length > 0 && <motion.p className="map-group" style={{ top: top(home.length) - 24 }} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={fading}>Found on arXiv</motion.p>}
          <svg width={size.w} height={height} aria-hidden="true">
            {rows.map((p, r) => (
              <g key={p.paper_id} className={reading === p.paper_id ? "row reading" : "row"} style={{animationDelay:`${r*9}ms`}} transform={`translate(${label} ${top(r) + (rowH - cellH) / 2})`}>
                {Array.from({ length: Math.max(p.pages, 1) }, (_, i) => {
                  const id = `${p.paper_id}/${i + 1}`;
                  return <rect key={i} x={i * pitch} width={pitch - gap} height={cellH} rx={Math.min(2, pitch / 5)} style={{ animationDelay: `${(i + r * 0.6) * 9}ms` }}
                    className={!p.pages ? "cell unopened" : quoted.has(id) ? "cell quoted" : seen.has(id) ? "cell seen" : "cell"}
                    data-focus={focus === id || (hover?.paper === p && hover.page === i + 1) || undefined} />;
                })}
              </g>
            ))}
            {legs.map((d, i) => <motion.path key={`${i}-${d}`} d={d} className="route-under" initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ ...moving, duration: 0.8 }} />)}
            {legs.map((d, i) => <motion.path key={`${i}+${d}`} d={d} className="route" initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ ...moving, duration: 0.8 }} />)}
            {placed.map((s, i) => (
              <motion.g key={s.n} initial={{ opacity: 0, scale: 0.4 }} animate={{ opacity: 1, scale: 1 }} transition={{ ...entering, delay: i && i === placed.length - 1 ? 0.6 : 0 }}
                style={{ transformOrigin: `${s.x}px ${s.y}px` }}>
                <circle cx={s.x} cy={s.y} r="9.5" className="stop" /><text x={s.x} y={s.y + 3.8} className="stop-n">{s.n}</text>
              </motion.g>
            ))}
          </svg>
          <AnimatePresence>
            {hover && (
              <motion.div className="map-tip" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ ...fading, duration: 0.1 }}
                style={{ left: Math.min(Math.max(hover.x, 120), size.w - 120), top: hover.y < 70 ? hover.y + rowH + 4 : hover.y - 4, translate: hover.y < 70 ? "-50% 0" : "-50% -100%" }}>
                <b>{shortName(hover.paper)}, page {hover.page}</b>
                <span>{[...hover.paper.sections].reverse().find(s => s.page <= hover.page)?.name}</span>
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      )}
    </div>
  );
}

import type { Hit, Paper, Result, Step, StreamEvent } from "./api";

export type Phase = "running" | "done" | "failed" | "stopped";
export interface Run { question: string; phase: Phase; steps: Step[]; live: Step | null; result: Result | null; error: string; streamId: string; began: number }

export const newRun = (question: string): Run =>
  ({ question, phase: "running", steps: [], live: null, result: null, error: "", streamId: "", began: performance.now() });

export function advance(run: Run, e: StreamEvent): Run {
  switch (e.type) {
    case "open": return { ...run, streamId: e.id };
    case "start": return { ...run, live: e.step };
    case "step": return { ...run, live: null, steps: [...run.steps, e.step] };
    case "result": return { ...run, live: null, phase: "done", result: e.result };
    case "error": return { ...run, live: null, phase: "failed", error: e.detail };
    case "stopped": return { ...run, live: null, phase: "stopped" };
  }
}

/** A place the assistant went: one for each tool call that found something. */
export interface Stop { n: number; paper: string; page: number; hits: Hit[] }

export const isLookup = (s: Step) => s.kind === "tool";

export function stops(steps: Step[]): Stop[] {
  return steps.filter(isLookup).flatMap((s, i) => {
    const hits = s.output.passages ?? [], first = hits[0];
    return first ? [{ n: i + 1, paper: first.paper, page: first.page, hits }] : [];
  });
}

/** "Memory-R1" for "Memory-R1: Enhancing Large Language Model Agents ...". */
export function shortName(p: Pick<Paper, "short" | "title">): string {
  const lead = p.title.split(": ")[0]!;
  return p.short || (lead.length <= 28 ? lead : p.title);
}

const text = (v: unknown) => (typeof v === "string" ? v : "");

/** What a step is doing (while it runs) or did (once it has ended), in the reader's words. */
export function describe(s: Step, live: boolean, name: (id: string) => string): { title: string; note: string } {
  const o = s.output, q = text(s.input.query);
  if (s.kind === "tool") {
    const title = s.name === "search_index" ? `${live ? "Searching" : "Searched"} the library for “${q}”`
      : s.name === "search_arxiv" ? `${live ? "Searching" : "Searched"} arXiv for “${q}”`
      : s.name === "read_section" ? `${live ? "Reading" : "Read"} “${text(s.input.section)}” in ${name(text(s.input.paper_id))}`
      : s.name;
    if (live) return { title, note: s.name === "read_section" ? "A paper opened for the first time takes about a minute" : "" };
    const hits = o.passages ?? [], papers = new Set(hits.map(h => h.paper)).size;
    const found = s.name === "search_arxiv" ? plural(papers, "paper") : `${plural(hits.length, "passage")} from ${plural(papers, "paper")}`;
    return { title, note: s.error ? text(o.message) || s.error : hits.length ? found : "Nothing found" };
  }
  if (s.error) return { title: "This step failed", note: s.error.replace(/^\w+: /, "") };
  switch (s.kind) {
    case "route": return live ? { title: "Choosing how to look", note: "" }
      : { title: o.route === "simple" ? "Chose one quick search" : "Chose the full search", note: o.reason ?? "" };
    case "grade": return live ? { title: "Checking whether the results help", note: "" }
      : { title: o.verdict === "weak" ? "The results looked weak" : "The results help", note: o.verdict === "weak" ? (o.reason ?? "") : "" };
    case "verify": return live ? { title: "Checking the quotes", note: "" }
      : { title: "Checked the quotes", note: `${o.verified ?? 0} of ${o.citations ?? 0} found word for word` };
    case "repair": return { title: live ? "Correcting the quotes" : "Corrected the quotes", note: "" };
    default: return { title: live ? "Thinking" : o.tool_calls ? "Decided where to look" : "Wrote the answer", note: "" };
  }
}

export const plural = (n: number, word: string) => `${n.toLocaleString("en")} ${word}${n === 1 ? "" : "s"}`;
export const tokens = (r: Result) => r.usage.input_tokens + r.usage.output_tokens + r.usage.cache_read_tokens + r.usage.cache_write_tokens;

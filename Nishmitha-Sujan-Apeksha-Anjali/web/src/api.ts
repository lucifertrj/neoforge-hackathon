import { accessKey } from "./store";

export type Mode = "auto" | "rag" | "agent";
export type Status = "answered" | "partial" | "not_found" | "unsupported";

export interface Paper { paper_id: string; short: string; title: string; year: string; url: string; pages: number; sections: { name: string; page: number }[] }
export interface Hit { id: string; paper: string; section: string; page: number; title?: string }
export interface Step {
  i: number; kind: string; name: string; seconds: number; error: string;
  input: Record<string, unknown>;
  output: { passages?: Hit[]; message?: string; verdict?: string; reason?: string; route?: string; verified?: number; citations?: number; tool_calls?: { name: string }[] };
}
export interface Citation {
  n: number; evidence_id: string; quote: string; verified: boolean; warning: string;
  paper_id: string; title: string; section: string; page: number; url: string;
}
export interface Result {
  run_id: string; question: string; mode: string; tool_calls: number; seconds: number; route: string;
  answer: { status: Status; text: string; citations: Citation[] };
  usage: { input_tokens: number; output_tokens: number; cache_read_tokens: number; cache_write_tokens: number; cost_usd: number };
}
export interface PageView { page: number; pages: number; width: number; height: number; image: string; marks: [number, number, number, number][] }
export type StreamEvent =
  | { type: "open"; id: string } | { type: "start"; step: Step } | { type: "step"; step: Step }
  | { type: "result"; result: Result } | { type: "error"; detail: string } | { type: "stopped" };

export class ApiError extends Error {
  constructor(readonly status: number, message: string) { super(message); }
}

async function call(path: string, init: RequestInit = {}): Promise<Response> {
  const key = accessKey.get();
  let res: Response;
  try {
    res = await fetch(path, { ...init, headers: { "Content-Type": "application/json", ...(key && { Authorization: `Bearer ${key}` }) } });
  } catch (e) {
    if (init.signal?.aborted) throw e;
    throw new ApiError(0, "The server could not be reached. Check that it is running, then ask again.");
  }
  if (res.ok) return res;
  const detail: unknown = (await res.json().catch(() => ({}))).detail;
  throw new ApiError(res.status, typeof detail === "string" ? sentence(detail) : `The server answered ${res.status}.`);
}

/** The server's messages are written for logs too: start with a capital, end with a full stop. */
export const sentence = (s: string) => s.charAt(0).toUpperCase() + s.slice(1) + (/[.!?]$/.test(s) ? "" : ".");

const json = async <T,>(path: string, signal?: AbortSignal) => (await call(path, { signal })).json() as Promise<T>;
export const getPapers = () => json<Paper[]>("v1/papers");
export const getPaper = (id: string) => json<Paper>(`v1/papers/${id}`);
export const getRun = (id: string) => json<{ question: string; steps: Step[]; result: Result | null; error: string }>(`v1/runs/${id}`);
export const getPage = (paper: string, page: number, quote: string, signal: AbortSignal) =>
  json<PageView>(`v1/papers/${paper}/pages/${page}?quote=${encodeURIComponent(quote)}`, signal);
export const stopStream = (id: string) => call(`v1/ask/${id}/stop`, { method: "POST" }).catch(() => undefined);

export async function* ask(question: string, mode: Mode): AsyncGenerator<StreamEvent> {
  const res = await call("v1/ask/stream", { method: "POST", body: JSON.stringify({ question, mode }) });
  const reader = res.body!.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "", finished = false;
  for (;;) {
    const { value, done } = await reader.read().catch(() => ({ value: undefined, done: true as const }));
    if (done) break;
    buffer += value;
    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() ?? "";
    for (const block of blocks) {
      const kind = /^event: (.*)$/m.exec(block)?.[1], data = /^data: (.*)$/m.exec(block)?.[1];
      if (!kind || !data) continue;
      const body = JSON.parse(data);
      if (kind === "open") yield { type: "open", id: body.id };
      else if (kind === "start" || kind === "step") yield { type: kind, step: body };
      else if (kind === "result") { finished = true; yield { type: "result", result: body }; }
      else if (kind === "stopped") { finished = true; yield { type: "stopped" }; }
      else if (kind === "error") { finished = true; yield { type: "error", detail: sentence(body.detail) }; }
    }
  }
  if (!finished) yield { type: "error", detail: "The connection closed before the answer arrived. Ask again." };
}

import { accessKey, connection } from "./store";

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

const hosted = import.meta.env.VITE_HOSTED === "true";
let active: Provider = "local";
let credential = "";
let expiry: number | undefined;
let request: AbortController | undefined;
function clearHosted() {
  credential = "";
  active = "local";
  window.clearTimeout(expiry);
  request?.abort();
  connection.clear();
}

async function call(path: string, init: RequestInit = {}): Promise<Response> {
  const key = accessKey.get();
  let res: Response;
  try {
    res = await fetch(path, { ...init, redirect: "error", cache: "no-store", headers: { "Content-Type": "application/json", ...(key && { Authorization: `Bearer ${key}` }), ...(connection.get() && {"X-RPA-Session":connection.get()}), ...init.headers } });
  } catch (e) {
    if (init.signal?.aborted) throw e;
    throw new ApiError(0, "The server could not be reached. Check that it is running, then ask again.");
  }
  if (res.ok) return res;
  if (res.status === 410 && connection.get()) {
    connection.clear();
    window.dispatchEvent(new Event("rpa-expired"));
  }
  const detail: unknown = (await res.json().catch(() => ({}))).detail;
  throw new ApiError(res.status, typeof detail === "string" ? sentence(detail) : `The server answered ${res.status}.`);
}

/** The server's messages are written for logs too: start with a capital, end with a full stop. */
export const sentence = (s: string) => s.charAt(0).toUpperCase() + s.slice(1) + (/[.!?]$/.test(s) ? "" : ".");

const json = async <T,>(path: string, signal?: AbortSignal) => (await call(path, { signal })).json() as Promise<T>;
export type Provider = "groq" | "gemini" | "local";
export interface Capabilities { local_only: boolean; plain_pdf: boolean; providers: boolean; provider: Provider | ""; model: string }
export const getCapabilities = async () => {
  const caps = await json<Capabilities>("v1/capabilities");
  return hosted ? {...caps,local_only: active==="local"} : caps;
};
export async function connect(provider: Provider, key: string) {
  if (provider !== "local" && !window.isSecureContext) throw new Error("Use HTTPS or localhost to connect a provider.");
  if (provider !== "local" && !/^[!-~]+$/.test(key)) throw new Error("Check your key for spaces or invalid characters.");
  const response = await call("v1/session/" + provider, {method: "POST", headers: key ? {"X-Provider-Key":key} : {}, signal: AbortSignal.timeout(20000)});
  const data = await response.json() as {token:string; provider:Provider; model:string};
  if (hosted) {
    clearHosted();
    active = provider;
    credential = key;
    expiry = window.setTimeout(() => {
      clearHosted();
      window.dispatchEvent(new Event("rpa-expired"));
    }, 3600000);
  } else connection.save(data.token);
  return data;
}
export const disconnect = async () => {
  if (hosted) clearHosted();
  else await call("v1/session", {method:"DELETE", signal:AbortSignal.timeout(8000)});
};
export const getPapers = () => json<Paper[]>("v1/papers");
export const getPaper = (id: string) => json<Paper>(`v1/papers/${id}`);
type Replay = { question: string; steps: Step[]; result: Result | null; error: string };
export async function getRun(id: string): Promise<Replay> {
  if (!hosted) return json<Replay>(`v1/runs/${id}`);
  const item = JSON.parse(sessionStorage.getItem("rpa-history") ?? "[]").find((x:{id:string})=>x.id===id);
  if (!item?.replay) throw new Error("History unavailable");
  return item.replay;
}
let counts: Promise<Record<string, number>> | undefined;
export async function getPage(paper: string, page: number, quote: string, signal: AbortSignal): Promise<PageView> {
  const url = `v1/papers/${paper}/pages/${page}?quote=${encodeURIComponent(quote)}`;
  if (hosted) {
    try {
      counts ??= fetch("./reader/counts.json").then(res => res.json() as Promise<Record<string, number>>).catch(error => {
        counts = undefined;
        throw error;
      });
      const read = async (n: number) => {
        const img = new Image();
        img.src = `./reader/${encodeURIComponent(paper)}/${n}.webp`;
        await img.decode();
        return { image: img.src, width: img.naturalWidth, height: img.naturalHeight };
      };
      const [library, image, match] = await Promise.all([
        counts, read(page), quote
          ? json<Pick<PageView, "page" | "marks">>(url + "&marks_only=true", signal)
          : { page, marks: [] },
      ]);
      signal.throwIfAborted();
      if (library[paper]) return { ...match, pages: library[paper], ...(match.page === page ? image : await read(match.page)) };
    } catch {
      signal.throwIfAborted();
      // Older deployments and missing assets can still use the PDF renderer.
    }
  }
  return json<PageView>(url, signal);
}
export const stopStream = (id: string) => hosted ? request?.abort() : call(`v1/ask/${id}/stop`, { method: "POST" }).catch(() => undefined);

// Keep landing-page examples isolated from the user's workspace and provider.
export async function localExamples(){
  const res=await call("v1/session/local",{method:"POST"});
  const {token,provider}=await res.json();
  if(!token||provider!=="local")throw new Error("Local search unavailable");
  const headers={"X-RPA-Session":token};
  return {
    search:(question:string,signal:AbortSignal)=>ask(question,"auto",{headers,signal}),
    close:()=>call("v1/session",{method:"DELETE",headers}).catch(()=>undefined)
  };
}

export async function* ask(question: string, mode: Mode, options:Pick<RequestInit,"headers"|"signal">={}): AsyncGenerator<StreamEvent> {
  if (hosted && !options.signal) {
    request = new AbortController();
    options = { signal:request.signal, headers: {"X-Citefold-Provider":active, ...(credential ? {"X-Provider-Key":credential} : {})} };
  }
  const res = await call("v1/ask/stream", { ...options, method: "POST", body: JSON.stringify({ question, mode }) });
  const reader = res.body!.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "", finished = false;
  for (;;) {
    const { value, done } = await reader.read().catch(() => ({ value: undefined, done: true as const }));
    if (done) break;
    buffer += value;
    const blocks = buffer.split(/\r?\n\r?\n/);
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
  if (options.signal?.aborted) yield {type:"stopped"};
  else if (!finished) yield { type: "error", detail: "The connection closed before the answer arrived. Ask again." };
}

import { getPage, type PageView } from "./api";

// One cache per mounted workspace. A page can have different marks for each quote.
export function createPageCache() {
  const entries = new Map<string, { request: Promise<PageView>; controller: AbortController }>();

  function load(paper: string, page: number, quote: string) {
    const key = JSON.stringify([paper, page, quote]);
    const hit = entries.get(key);
    if (hit) {
      entries.delete(key);
      entries.set(key, hit);
      return hit.request;
    }
    const controller = new AbortController();
    const request = getPage(paper, page, quote, controller.signal).then(async view => {
      const image = new Image();
      image.src = view.image;
      await image.decode();
      return view;
    });
    entries.set(key, { request, controller });
    // Eviction drops the reference without interrupting a page already being read.
    if (entries.size > (import.meta.env.VITE_HOSTED === "true" ? 24 : 6)) entries.delete(entries.keys().next().value!);
    void request.catch(() => {
      if (entries.get(key)?.request === request) entries.delete(key);
    });
    return request;
  }

  function clear() {
    for (const entry of entries.values()) entry.controller.abort();
    entries.clear();
  }
  return { load, clear };
}

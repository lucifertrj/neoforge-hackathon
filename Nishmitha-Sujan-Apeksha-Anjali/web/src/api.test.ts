import { afterEach, expect, test, vi } from "vitest";
import { ask } from "./api";

afterEach(() => vi.unstubAllGlobals());

async function events(chunks: string[]) {
  const stream = new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(new TextEncoder().encode(chunk));
      controller.close();
    },
  });
  vi.stubGlobal("fetch", async () => new Response(stream));
  const result = [];
  for await (const event of ask("question", "auto")) result.push(event);
  return result;
}

test("stream accepts split CRLF separators and ignores heartbeats", async () => {
  expect(await events([': waiting\r\n\r\nevent: open\r\ndata: {"id":"a"}\r', '\n\r\nevent: stopped\r\ndata: {}\r\n\r\n']))
    .toEqual([{ type: "open", id: "a" }, { type: "stopped" }]);
});

test("a truncated stream ends with a retryable error", async () => {
  const result = await events(['event: open\ndata: {"id":"a"}\n\n']);
  expect(result.at(-1)?.type).toBe("error");
});

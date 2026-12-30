import { describe, expect, test } from "vitest";
import type { Step } from "./api";
import { parse } from "./markdown";
import { path, street } from "./route";
import { advance, describe as words, newRun, shortName, stops } from "./run";

const step = (s: Partial<Step>): Step => ({ i: 1, kind: "tool", name: "search_index", seconds: 1, error: "", input: { query: "q" }, output: {}, ...s });
const hit = (paper: string, page: number) => ({ id: "E1", paper, section: "s", page });

describe("answers", () => {
  test("every kind of block is recognised", () => {
    const kinds = parse("Intro\nstill intro\n\n# Head\n- a\n- b\n1. x\n\n| h | i |\n| --- | --- |\n| a \\| b | 2 |\n```\n- code\n```").map(b => b.kind);
    expect(kinds).toEqual(["p", "h", "ul", "ol", "table", "code"]);
  });
  test("a table keeps escaped bars and drops the rule", () => {
    expect(parse("| h |\n| --- |\n| a \\| b |")).toEqual([{ kind: "table", rows: [["h"], ["a | b"]] }]);
  });
  test("odd input ends", () => { for (const s of ["", "|", "```", "#", "-", "1.", "| |\n|", "#######  x"]) expect(Array.isArray(parse(s))).toBe(true); });
});

describe("the route", () => {
  test("goes along streets, never diagonally", () => {
    const p = street({ x: 10, y: 10 }, { x: 90, y: 100 }, 20);
    for (let i = 1; i < p.length; i++) expect(p[i]!.x === p[i - 1]!.x || p[i]!.y === p[i - 1]!.y).toBe(true);
  });
  test("starts and ends where it should, even when nothing moves", () => {
    expect(path(street({ x: 0, y: 0 }, { x: 40, y: 60 }, 20), 6)).toMatch(/^M0 0L.*L40 60$/);
    expect(path(street({ x: 5, y: 5 }, { x: 5, y: 5 }, 20), 6)).not.toContain("NaN");
  });
  test("has one stop for each lookup that found something, numbered like the list", () => {
    const s = [step({}), step({ kind: "grade" }), step({ output: { passages: [hit("a", 3), hit("b", 1)] } })];
    expect(stops(s).map(x => [x.n, x.paper, x.page])).toEqual([[2, "a", 3]]);
  });
});

test("a run moves from question to answer, and a live step gives way to the finished one", () => {
  let r = newRun("q");
  r = advance(r, { type: "start", step: step({}) });
  expect(r.live).not.toBeNull();
  r = advance(r, { type: "step", step: step({}) });
  expect([r.live, r.steps.length, r.phase]).toEqual([null, 1, "running"]);
  expect(advance(r, { type: "error", detail: "x" }).phase).toBe("failed");
});

test("steps are told in the reader's words", () => {
  const name = () => "Zep";
  expect(words(step({ name: "read_section", input: { paper_id: "1", section: "Results" } }), true, name).title).toBe("Reading “Results” in Zep");
  expect(words(step({ kind: "model", error: "LLMError: busy" }), false, name)).toEqual({ title: "This step failed", note: "busy" });
  expect(shortName({ short: "", title: "Memory-R1: Enhancing" })).toBe("Memory-R1");
});

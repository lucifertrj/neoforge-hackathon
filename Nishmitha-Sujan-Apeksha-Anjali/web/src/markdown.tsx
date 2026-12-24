import type { ReactNode } from "react";

/** The part of Markdown that answers use, turned into elements. Nothing is ever inserted as HTML. */
export type Block =
  | { kind: "p"; text: string } | { kind: "h"; text: string } | { kind: "code"; text: string }
  | { kind: "ul"; items: string[] } | { kind: "ol"; items: string[] } | { kind: "table"; rows: string[][] };

const isRow = (l: string) => /^\s*\|/.test(l), isBullet = (l: string) => /^\s*[-*]\s/.test(l), isNumber = (l: string) => /^\s*\d+[.)]\s/.test(l);

export function parse(source: string): Block[] {
  const lines = source.split("\n"), out: Block[] = [];
  let i = 0;
  const take = (test: (l: string) => boolean) => { const from = i; while (i < lines.length && test(lines[i]!)) i++; return lines.slice(from, i); };
  while (i < lines.length) {
    const line = lines[i]!;
    if (!line.trim()) i++;
    else if (/^\s*```/.test(line)) { i++; out.push({ kind: "code", text: take(l => !/^\s*```/.test(l)).join("\n") }); i++; }
    else if (isRow(line)) {
      const rows = take(isRow).filter(l => !/^\s*\|[\s:|-]+$/.test(l));
      out.push({ kind: "table", rows: rows.map(l => l.trim().replace(/^\||\|$/g, "").split(/(?<!\\)\|/).map(c => c.trim().replace(/\\\|/g, "|"))) });
    } else if (isBullet(line)) out.push({ kind: "ul", items: take(isBullet).map(l => l.replace(/^\s*[-*]\s+/, "")) });
    else if (isNumber(line)) out.push({ kind: "ol", items: take(isNumber).map(l => l.replace(/^\s*\d+[.)]\s+/, "")) });
    else if (/^#{1,6}\s/.test(line)) { i++; out.push({ kind: "h", text: line.replace(/^#+\s+/, "") }); }
    else out.push({ kind: "p", text: take(l => !!l.trim() && !isRow(l) && !isBullet(l) && !isNumber(l) && !/^(#{1,6}\s|\s*```)/.test(l)).join(" ") });
  }
  return out;
}

const INLINE = /`([^`]+)`|\*\*(.+?)\*\*|\*([^*\s][^*]*)\*|\[(\d{1,3}(?:\s*,\s*\d{1,3})*)\]/g;

export function inline(text: string, cite: (n: number, key: string) => ReactNode): ReactNode[] {
  const out: ReactNode[] = [];
  let at = 0;
  for (const m of text.matchAll(INLINE)) {
    const key = `${m.index}`;
    // A reference stays on the line of the words it supports.
    out.push(m[4] ? text.slice(at, m.index).replace(/\s*$/, "\u00a0") : text.slice(at, m.index));
    if (m[1]) out.push(<code key={key}>{m[1]}</code>);
    else if (m[2]) out.push(<strong key={key}>{inline(m[2], cite)}</strong>);
    else if (m[3]) out.push(<em key={key}>{inline(m[3], cite)}</em>);
    else out.push(...m[4]!.split(",").map((n, i) => cite(Number(n), `${key}-${i}`)));
    at = m.index + m[0].length;
  }
  return [...out, text.slice(at)];
}

export function Blocks({ source, cite, wrap }: { source: string; cite: (n: number, key: string) => ReactNode; wrap: (node: ReactNode, i: number) => ReactNode }) {
  const t = (s: string) => inline(s, cite);
  return parse(source).map((b, i) => wrap(
    b.kind === "p" ? <p>{t(b.text)}</p>
    : b.kind === "h" ? <h3>{t(b.text)}</h3>
    : b.kind === "code" ? <pre>{b.text}</pre>
    : b.kind === "ul" ? <ul>{b.items.map((x, j) => <li key={j}>{t(x)}</li>)}</ul>
    : b.kind === "ol" ? <ol>{b.items.map((x, j) => <li key={j}>{t(x)}</li>)}</ol>
    : <div className="table" tabIndex={0} role="region" aria-label="Table"><table>
        <thead><tr>{b.rows[0]?.map((c, j) => (c ? <th key={j}>{t(c)}</th> : <td key={j} />))}</tr></thead>
        <tbody>{b.rows.slice(1).map((r, j) => <tr key={j}>{r.map((c, k) => <td key={k}>{t(c)}</td>)}</tr>)}</tbody>
      </table></div>, i));
}

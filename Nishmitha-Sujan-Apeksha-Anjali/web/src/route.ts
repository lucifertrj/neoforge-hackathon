export interface Point { x: number; y: number }

/** A route along the streets of the map: down the gap between two rows, never diagonally across the papers. */
export function street(from: Point, to: Point, rowHeight: number): Point[] {
  if (from.y === to.y) {
    const lane = from.y + rowHeight / 2;
    return [from, { x: from.x, y: lane }, { x: to.x, y: lane }, to];
  }
  const lane = to.y > from.y ? to.y - rowHeight / 2 : to.y + rowHeight / 2;
  return [from, { x: from.x, y: lane }, { x: to.x, y: lane }, to];
}

/** SVG path through the points, with rounded corners. */
export function path(points: Point[], radius: number): string {
  const p = points.filter((q, i) => i === 0 || q.x !== points[i - 1]!.x || q.y !== points[i - 1]!.y);
  if (!p.length) return "";
  let d = `M${p[0]!.x} ${p[0]!.y}`;
  for (let i = 1; i < p.length - 1; i++) {
    const a = p[i - 1]!, b = p[i]!, c = p[i + 1]!;
    const r = Math.min(radius, dist(a, b) / 2, dist(b, c) / 2), s = toward(b, a, r), e = toward(b, c, r);
    d += `L${s.x} ${s.y}Q${b.x} ${b.y} ${e.x} ${e.y}`;
  }
  const last = p[p.length - 1]!;
  return `${d}L${last.x} ${last.y}`;
}

const dist = (a: Point, b: Point) => Math.hypot(a.x - b.x, a.y - b.y);
const toward = (a: Point, b: Point, r: number): Point => {
  const d = dist(a, b) || 1;
  return { x: round(a.x + ((b.x - a.x) * r) / d), y: round(a.y + ((b.y - a.y) * r) / d) };
};
const round = (n: number) => Math.round(n * 10) / 10;

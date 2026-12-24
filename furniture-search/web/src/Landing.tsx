import { useEffect, useRef, useState } from 'react'
import { runSearch, type Search, type SearchResult } from './api'
import { typeOf } from './Photo'
import { photo, type PhotoName } from './photos'

const THINGS: { x: number; y: number; name: string; q: string; left?: boolean }[] = [
  { x: 30.5, y: 31, name: 'Floor lamp', q: 'wooden floor lamp' },
  { x: 44.6, y: 28, name: 'Woven wall art', q: 'round woven wall art' },
  { x: 86.3, y: 26.5, name: 'Ladder desk', q: 'ladder desk with shelves', left: true },
  { x: 54, y: 52, name: 'Throw pillow', q: 'boho throw pillow' },
  { x: 20, y: 69, name: 'Wood frame chair', q: 'wood frame accent chair with cream cushions' },
  { x: 57.5, y: 64.5, name: 'Round coffee table', q: 'round white coffee table with wood legs' },
  { x: 67.4, y: 71, name: 'Leather pouf', q: 'brown leather pouf' },
  { x: 41, y: 88, name: 'Red rug', q: 'red persian style area rug' },
]

const SHELVES: { name: string; type: string; q: string; image: PhotoName }[] = [
  { name: 'Sofas', type: 'Sofas', q: 'sofa', image: 'sofa-green' },
  { name: 'Beds', type: 'Beds', q: 'bed', image: 'bed-brown' },
  { name: 'Accent chairs', type: 'Accent Chairs', q: 'accent chair', image: 'chair-blue' },
  { name: 'Desks', type: 'Desks', q: 'desk', image: 'desk-white' },
  { name: 'Dining tables', type: 'Dining Tables', q: 'dining table', image: 'dining-black' },
  { name: 'Ceiling lights', type: 'Chandeliers', q: 'chandelier', image: 'light-ceiling' },
  { name: 'Patio sets', type: 'Outdoor Conversation Sets', q: 'patio set', image: 'patio' },
]

function Room({ onSearch }: { onSearch: (q: string) => void }) {
  const box = useRef<HTMLDivElement>(null)
  // On a phone the room is wider than the screen, so start in the middle of it.
  useEffect(() => { const b = box.current; if (b) b.scrollLeft = (b.scrollWidth - b.clientWidth) / 2 }, [])
  return (
    <div className="room" ref={box} tabIndex={-1}>
      <div className="room-inner">
        <img src={photo('hero').src} width="2200" height="1238" fetchPriority="high"
          alt="A sunny living room with a red patterned rug, a cream sofa, two wooden armchairs and woven baskets on the wall" />
        {THINGS.map((t, i) => (
          <button key={t.q} type="button" className={t.left ? 'thing left' : 'thing'} style={{ left: `${t.x}%`, top: `${t.y}%`, ['--i' as string]: i }}
            onClick={() => onSearch(t.q)} aria-label={`Search for ${t.q}`}><i /><span>{t.name}</span></button>
        ))}
      </div>
    </div>
  )
}

const EXAMPLE = '7 draw white dresser'
const VERDICT = { exact: 'Right', partial: 'Close', irrelevant: 'Wrong' }

function SideBySide({ onSearch }: { onSearch: (s: Partial<Search>) => void }) {
  const [data, setData] = useState<SearchResult | null>(null)
  useEffect(() => {
    const request = new AbortController()
    runSearch({ q: EXAMPLE, type: '', rating: '', width: '', compare: true }, request.signal).then(setData).catch(() => {})
    return () => request.abort()
  }, [])
  if (!data?.keyword) return null
  return (
    <section className="versus">
      <div className="versus-words">
        <h2>It knows what you mean</h2>
        <p>Someone typed “{EXAMPLE}”. A keyword search looks for “draw” and gets lost. This one looks for a dresser with seven drawers.</p>
        <p>The verdicts are from the people who labelled the dataset, not from us.</p>
        <button type="button" className="solid" onClick={() => onSearch({ q: EXAMPLE, compare: true })}>See all ten side by side</button>
      </div>
      {([['This search', data.results], ['Keyword search', data.keyword.results]] as const).map(([title, list]) => (
        <div key={title} className="versus-list"><h3>{title}</h3>
          <ol>{list.slice(0, 5).map((p) => (
            <li key={p.id}><span>{p.name}<small>{typeOf(p)}</small></span>
              <b className={p.label ?? 'unknown'}>{p.label ? VERDICT[p.label] : 'Not judged'}</b></li>
          ))}</ol>
        </div>
      ))}
    </section>
  )
}

export function Landing({ counts, onSearch }: { counts: Map<string, number>; onSearch: (s: Partial<Search>) => void }) {
  return (
    <main>
      <Room onSearch={(q) => onSearch({ q })} />
      <section className="shelves">
        <h2>Or start with one piece</h2>
        <ul>{SHELVES.map((s) => (
          <li key={s.name}><button type="button" onClick={() => onSearch({ q: s.q, type: s.type })}>
            <span className="crop"><img src={photo(s.image).src} alt="" loading="lazy" /></span>
            <strong>{s.name}</strong>{counts.has(s.type) && <span className="soft">{counts.get(s.type)!.toLocaleString('en')} to look through</span>}
          </button></li>
        ))}</ul>
      </section>
      <SideBySide onSearch={onSearch} />
    </main>
  )
}

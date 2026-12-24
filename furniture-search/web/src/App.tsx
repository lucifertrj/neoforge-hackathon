import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { getClasses, runSearch, type Product, type Search, type SearchResult } from './api'
import { Landing } from './Landing'
import { ProductPanel } from './ProductPanel'
import { Results } from './Results'
import { GapContext, UnitContext, type Unit } from './units'

const EXAMPLES = ['small couch for a reading corner', 'olive green console table', 'desk for a tiny bedroom']

function readUrl(): { search: Search; product: number | null } {
  const p = new URLSearchParams(location.search)
  return {
    search: {
      q: p.get('q') ?? '', type: p.get('type') ?? '', rating: p.get('rating') ?? '', width: p.get('width') ?? '',
      compare: p.has('compare'),
    },
    product: Number(p.get('product')) || null,
  }
}

function writeUrl(s: Search, product: number | null) {
  const p = new URLSearchParams()
  if (s.q) p.set('q', s.q)
  if (s.type) p.set('type', s.type)
  if (s.rating) p.set('rating', s.rating)
  if (s.width) p.set('width', s.width)
  if (s.compare) p.set('compare', '1')
  if (product) p.set('product', String(product))
  const next = p.size ? `?${p}` : location.pathname
  if (next !== (location.search || location.pathname)) history.pushState(null, '', next)
}

/** Let the browser animate between the two states where it can. */
const animate = (update: () => void) => {
  if (document.startViewTransition && !matchMedia('(prefers-reduced-motion: reduce)').matches) document.startViewTransition(() => flushSync(update))
  else update()
}

export function App() {
  const [start] = useState(readUrl)
  const [search, setSearch] = useState<Search>(start.search)
  const [text, setText] = useState(start.search.q)
  const [open, setOpen] = useState<number | null>(start.product)
  const [opened, setOpened] = useState<Product>()
  const [width, setWidth] = useState('')
  const [data, setData] = useState<SearchResult | null>(null)
  const [state, setState] = useState<'busy' | 'ready' | 'failed'>('busy')
  const [retry, setRetry] = useState(0)
  const [active, setActive] = useState<number | null>(null)
  const [classes, setClasses] = useState<{ name: string; count: number }[]>([])
  const [unit, setUnit] = useState<Unit>(() => (localStorage.getItem('unit') === 'cm' ? 'cm' : 'in'))
  const input = useRef<HTMLInputElement>(null)
  const landing = !search.q
  const counts = useMemo(() => new Map(classes.map((c) => [c.name, c.count])), [classes])

  const change = useCallback((next: Partial<Search>) => {
    const s = { ...readUrl().search, ...next }
    if (next.q !== undefined) { setText(next.q); scrollTo(0, 0) }
    writeUrl(s, null); setSearch(s)
  }, [])
  /** A new search from the front page starts with clean filters. */
  const begin = useCallback((next: Partial<Search>) => change({ type: '', rating: '', width: '', compare: false, ...next }), [change])
  const show = useCallback((p: Product | null) => {
    writeUrl(readUrl().search, p?.id ?? null)
    animate(() => { if (p) { setOpened(p); setActive(p.id) } setOpen(p?.id ?? null) })
  }, [])

  useEffect(() => { getClasses().then(setClasses).catch(() => {}) }, [])
  useEffect(() => { localStorage.setItem('unit', unit) }, [unit])
  useEffect(() => {
    setWidth(search.width ? String(unit === 'cm' ? Math.round(Number(search.width) * 2.54) : Number(search.width)) : '')
  }, [search.width, unit])
  useEffect(() => { document.title = search.q ? `${search.q}, furniture search` : 'Furniture search' }, [search.q])
  useEffect(() => {
    const back = () => { const u = readUrl(); setSearch(u.search); setText(u.search.q); setOpen(u.product) }
    const slash = (e: KeyboardEvent) => {
      if (e.key === '/' && !(e.target as HTMLElement).closest('input, select, dialog')) { e.preventDefault(); input.current?.select() }
    }
    addEventListener('popstate', back)
    addEventListener('keydown', slash)
    return () => { removeEventListener('popstate', back); removeEventListener('keydown', slash) }
  }, [])
  useEffect(() => {
    if (!search.q) { setData(null); return }
    const request = new AbortController()
    setState('busy')
    runSearch(search, request.signal)
      .then((d) => { setData(d); setActive(null); setState('ready') })
      .catch((e) => { if (e.name !== 'AbortError') setState('failed') })
    return () => request.abort()
  }, [search, retry])

  const applyWidth = () => {
    const n = Number(width), inches = unit === 'cm' ? n / 2.54 : n
    const next = n > 0 ? String(Math.min(300, Math.round(inches * 10) / 10)) : ''
    if (next !== search.width) change({ width: next })
  }
  const filtered = search.type || search.rating || search.width

  return (
    <UnitContext.Provider value={unit}><GapContext.Provider value={Number(search.width) || Infinity}>
      <header className={landing ? 'top landing' : 'top'}>
        <a href="/" className="brand" aria-label="Furniture search, home"><img src="/icon.svg" alt="" width="30" height="30" /><span>Furniture search</span></a>
        {landing && <h1>Describe the piece you have in mind</h1>}
        <form role="search" onSubmit={(e) => { e.preventDefault(); if (text.trim()) change({ q: text.trim() }) }}>
          <label className="sr" htmlFor="q">What are you looking for?</label>
          <input id="q" ref={input} type="search" value={text} maxLength={300} autoComplete="off" onChange={(e) => setText(e.target.value)}
            placeholder={landing ? 'A comfy chair for reading by the window' : 'Describe what you want'} />
          <button>Search</button>
        </form>
        <div className="units" role="group" aria-label="Units">
          {(['in', 'cm'] as const).map((u) => <button key={u} type="button" aria-pressed={unit === u} aria-label={u === 'in' ? 'Inches' : 'Centimetres'} onClick={() => setUnit(u)}>{u}</button>)}
        </div>
        {landing && <p className="examples">Try {EXAMPLES.map((e) => <button key={e} type="button" onClick={() => begin({ q: e })}>{e}</button>)}<span>or click something in this room.</span></p>}
      </header>

      {landing ? <Landing counts={counts} onSearch={begin} /> : (
        <main>
          <div className="filters">
            <label>Type
              <select value={search.type} onChange={(e) => change({ type: e.target.value })}>
                <option value="">Any type</option>
                {search.type && !counts.has(search.type) && <option>{search.type}</option>}
                {classes.map((c) => <option key={c.name} value={c.name}>{c.name.replaceAll('\ufffd', 'é')} ({c.count.toLocaleString('en')})</option>)}
              </select>
            </label>
            <label>Rating
              <select value={search.rating} onChange={(e) => change({ rating: e.target.value })}>
                <option value="">Any rating</option><option value="4">4 and up</option><option value="4.5">4.5 and up</option>
              </select>
            </label>
            <label>Fits a gap of
              <span className="gap"><input type="number" min="1" inputMode="decimal" placeholder="Any" value={width} onChange={(e) => setWidth(e.target.value)}
                onBlur={applyWidth} onKeyDown={(e) => { if (e.key === 'Enter') applyWidth() }} />{unit}</span>
            </label>
            {filtered && <button type="button" className="link" onClick={() => change({ type: '', rating: '', width: '' })}>Clear filters</button>}
            <span className="switches">
              <label className="check"><input type="checkbox" checked={search.compare} onChange={(e) => change({ compare: e.target.checked })} />Compare with keyword search</label>
            </span>
          </div>
          <div role="status" className="status">
            {state === 'busy' && !data && 'Searching 42,994 products'}
            {state === 'failed' && <span className="error">The search didn't run. Check that the server is on. <button type="button" className="link" onClick={() => setRetry((n) => n + 1)}>Search again</button></span>}
            {state !== 'failed' && data && (data.results.length
              ? <>Top {data.results.length} for <strong>{data.query}</strong> in {Math.max(1, Math.round(data.took_ms)).toLocaleString('en')} ms.{data.added.length > 0 && ` Also searched for ${data.added.join(' and ')}.`}</>
              : <>Nothing fits <strong>{data.query}</strong> with these filters. Try a wider gap or any type.</>)}
          </div>
          {state !== 'failed' && data && data.results.length > 0 &&
            <Results data={data} busy={state === 'busy'} active={active} morph={!open} onHover={setActive} onOpen={show} />}
        </main>
      )}
      <footer>Products, ratings and match verdicts come from Wayfair's WANDS research dataset, which has no pictures or prices. Photos are examples from Unsplash. Nothing here is for sale.</footer>
      {open && <ProductPanel id={open} known={opened?.id === open ? opened : data?.results.find((p) => p.id === open)} onClose={() => show(null)} onOpen={show} />}
    </GapContext.Provider></UnitContext.Provider>
  )
}

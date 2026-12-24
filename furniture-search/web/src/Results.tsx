import { useEffect, useRef } from 'react'
import type { Label, Product, SearchResult } from './api'
import { ProductPhoto, Swatch, typeOf } from './Photo'
import { useLength } from './units'

const VERDICT: Record<Label, string> = { exact: 'Exact match', partial: 'Partial match', irrelevant: 'Not a match' }

interface RowProps { product: Product; on: boolean; moved?: string; short?: boolean; onHover: (id: number) => void; onOpen: (p: Product) => void }

function Row({ product, on, moved, short, onHover, onOpen }: RowProps) {
  const length = useLength(), size = length.size(product)
  const looks = [product.colours[0], product.materials[0]].filter(Boolean).join(', ')
  return (
    <li className={on ? 'row on' : 'row'} data-id={product.id} onMouseEnter={() => onHover(product.id)} onFocus={() => onHover(product.id)}>
      <button type="button" className="name" onClick={() => onOpen(product)}>{product.name}</button>
      <span className="soft">{typeOf(product)}</span>
      {!short && looks && <span className="looks"><Swatch product={product} />{looks}</span>}
      <span className="numbers">
        <span>{size ?? 'Size not listed'}</span>
        <span className="soft">{product.rating ? `Rated ${product.rating} by ${product.rating_count.toLocaleString('en')}` : 'No ratings'}</span>
      </span>
      {(product.label || moved) && <span className="tags">{product.label && <span className={product.label}>{VERDICT[product.label]}</span>}{moved && <span className="soft">{moved}</span>}</span>}
    </li>
  )
}

function movement(product: Product, index: number, keyword: Product[]) {
  const before = keyword.findIndex((k) => k.id === product.id)
  if (before < 0) return 'Not in the keyword top 10'
  if (before === index) return 'Same place'
  return before > index ? `Up from ${before + 1}` : `Down from ${before + 1}`
}

const exact = (list: Product[]) => {
  const n = list.filter((p) => p.label === 'exact').length
  return `${n} exact ${n === 1 ? 'match' : 'matches'} in the top ${list.length}`
}

interface Props { data: SearchResult; busy: boolean; active: number | null; morph: boolean; onHover: (id: number) => void; onOpen: (p: Product) => void }

export function Results({ data, busy, active, morph, onHover, onOpen }: Props) {
  const list = useRef<HTMLDivElement>(null), results = data.results, keyword = data.keyword?.results
  const current = results.find((p) => p.id === active) ?? results[0]

  // Touch screens have no hover: the photo follows whichever result is under it.
  useEffect(() => {
    if (keyword || !matchMedia('(hover: none), (max-width: 60rem)').matches) return
    const watch = new IntersectionObserver((seen) => {
      const row = seen.find((s) => s.isIntersecting)
      if (row) onHover(Number((row.target as HTMLElement).dataset.id))
    }, { rootMargin: '-42% 0px -46% 0px' })
    list.current?.querySelectorAll('.row').forEach((r) => watch.observe(r))
    return () => watch.disconnect()
  }, [data, keyword, onHover])

  const rows = (items: Product[], compare: boolean, moved: boolean) => (
    <ol>{items.map((p, i) => <Row key={p.id} product={p} on={p.id === (compare ? active : current.id)} short={compare} moved={moved ? movement(p, i, keyword!) : undefined} onHover={onHover} onOpen={onOpen} />)}</ol>
  )
  return keyword ? (
    <div className="compare" data-busy={busy}>
      <section aria-labelledby="by-meaning"><h2 id="by-meaning">This search</h2>{data.labelled_query && <p className="soft">{exact(results)}</p>}{rows(results, true, true)}</section>
      <section aria-labelledby="by-word"><h2 id="by-word">Keyword search</h2>
        {data.labelled_query && keyword.length > 0 && <p className="soft">{exact(keyword)}</p>}
        {keyword.length ? rows(keyword, true, false) : <p>No product contains these words.</p>}</section>
    </div>
  ) : (
    <div className="split" data-busy={busy}>
      <div className="stage"><ProductPhoto product={current} morph={morph} /></div>
      <div className="list" ref={list}>{rows(results, false, false)}</div>
    </div>
  )
}

import { useContext, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { getProduct, type Product, type ProductDetail } from './api'
import { ProductPhoto, Swatch, typeOf } from './Photo'
import { GapContext, useLength } from './units'

const sentence = (words: string[]) => {
  const text = words.join(', ')
  return text.charAt(0).toUpperCase() + text.slice(1)
}

/** `known` is what the results already hold, so the view opens at once. */
export function ProductPanel({ id, known, onClose, onOpen }: { id: number; known?: Product; onClose: () => void; onOpen: (p: Product) => void }) {
  const dialog = useRef<HTMLDialogElement>(null), text = useRef<HTMLDivElement>(null)
  const [detail, setDetail] = useState<ProductDetail | null>(null)
  const [failed, setFailed] = useState(false)
  const length = useLength(), gap = useContext(GapContext)
  const product = detail?.id === id ? detail : known

  useLayoutEffect(() => { if (!dialog.current?.open) dialog.current?.showModal() }, [])
  useEffect(() => {
    const request = new AbortController()
    setFailed(false)
    text.current?.scrollTo(0, 0); dialog.current?.scrollTo(0, 0)
    getProduct(id, request.signal).then(setDetail).catch((e) => { if (e.name !== 'AbortError') setFailed(true) })
    return () => request.abort()
  }, [id])

  const facts: [string, string][] = product ? ([
    ['Width', product.widths.length ? length.range(product.widths) : ''],
    [product.kind === 'rug' ? 'Length' : 'Depth', product.depths.length ? length.range(product.depths) : ''],
    ['Height', product.heights.length ? length.range(product.heights) : ''],
    ['Colour', sentence(product.colours)],
    ['Material', sentence(product.materials)],
    ['Style', product.style ? sentence([product.style]) : ''],
    ['Holds up to', product.capacity ? `${product.capacity.toLocaleString('en')} lb (${Math.round(product.capacity * 0.4536).toLocaleString('en')} kg)` : ''],
  ] as [string, string][]).filter(([, value]) => value) : []
  const fits = product && Number.isFinite(gap) && product.widths.some((w) => w <= gap)

  return (
    <dialog ref={dialog} className="panel" aria-labelledby="panel-name" onClose={onClose}
      onClick={(e) => { if (e.target === dialog.current) dialog.current?.close() }}>
      <button type="button" className="close" onClick={() => dialog.current?.close()}>Close</button>
      {product && <ProductPhoto product={product} morph />}
      <div className="panel-text" ref={text}>
        {failed && <p className="error" id={product ? undefined : 'panel-name'}>The full details didn't load. Close this and open it again.</p>}
        {!product && !failed && <p id="panel-name">Loading the product</p>}
        {product && <>
          <h2 id="panel-name">{product.name}</h2>
          <p className="soft">{typeOf(product)}. {product.rating
            ? `Rated ${product.rating} out of 5 by ${product.rating_count.toLocaleString('en')} ${product.rating_count === 1 ? 'person' : 'people'}.` : 'No ratings yet.'}</p>
          {fits && <p className="fits">Fits your {length.one(gap)} gap</p>}
          <dl>{facts.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{name === 'Colour' && <Swatch product={product} />}{value}</dd></div>)}</dl>
          <p className="description">{product.description || "This product doesn't have a description."}</p>
        </>}
        {detail?.id === id && detail.similar.length > 0 && <>
          <h3>Similar products</h3>
          <ul className="similar">{detail.similar.map((s) => (
            <li key={s.id}><button type="button" onClick={() => onOpen(s)}><Swatch product={s} /><span>{s.name}</span><small>{length.size(s) ?? 'Size not listed'}</small></button></li>
          ))}</ul>
        </>}
      </div>
    </dialog>
  )
}

import type { Product } from './api'
import { colourOf, UNKNOWN } from './colour'
import { photoFor } from './photos'

export const typeOf = (p: Product) => (p.classes[0] ?? 'Type not listed').replaceAll('\ufffd', 'é')

/** The big picture beside the results and in the product view. Changes cross-fade. */
export function ProductPhoto({ product, morph }: { product: Product; morph: boolean }) {
  const found = photoFor(product)
  return (
    <figure className="photo" style={{ viewTransitionName: morph ? 'piece' : 'none' }}>
      {found
        ? <img key={found.src} src={found.src} alt={`Example photo of ${found.what}`} />
        : <div key={product.id} className="nophoto" style={{ ['--c' as string]: colourOf(product.colours) }}><span>{typeOf(product)}</span></div>}
      <figcaption>
        {found ? <>Example of {found.what}, not this exact product. <a href={found.credit} target="_blank" rel="noreferrer">Photo from Unsplash</a></>
          : 'No example photo for this type of product.'}
      </figcaption>
    </figure>
  )
}

export function Swatch({ product }: { product: Product }) {
  const colour = colourOf(product.colours)
  return colour === UNKNOWN ? null : <span className="swatch" style={{ background: colour }} />
}

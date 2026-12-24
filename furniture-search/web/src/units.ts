import { createContext, useContext } from 'react'
import type { Product } from './api'

export type Unit = 'in' | 'cm'
/** The width filter in inches, so drawings show a size that passes it. */
export const GapContext = createContext(Infinity)
export const UnitContext = createContext<Unit>('in')

const show = (inches: number, unit: Unit) =>
  unit === 'cm' ? String(Math.round(inches * 2.54)) : String(Math.round(inches * 10) / 10)

export function useLength() {
  const unit = useContext(UnitContext), gap = useContext(GapContext)
  return {
    unit,
    box: (p: Product) => footprint(p, gap),
    one: (inches: number) => `${show(inches, unit)} ${unit}`,
    /** A product sold in several sizes gives a range. */
    range: (sizes: number[]) => {
      const low = sizes[0], high = sizes[sizes.length - 1]
      return low === high ? `${show(low, unit)} ${unit}` : `${show(low, unit)} to ${show(high, unit)} ${unit}`
    },
    /** Width by height, or by length for things that lie flat. */
    size: (p: Product) => {
      const box = footprint(p, gap)
      if (!box) return null
      const second = p.kind === 'rug' ? box.length : box.h
      return `${show(box.w, unit)} × ${show(second, unit)} ${unit}`
    },
  }
}

const at = (sizes: number[], share: number) => sizes[Math.round(share * (sizes.length - 1))]

/** The size to draw, in inches: the largest listed, or the largest that fits a gap.
 *  The catalogue lists widths and heights separately, so for products sold in several
 *  sizes they are paired by order, smallest with smallest. Null means too little to draw. */
export function footprint(p: Product, gap = Infinity): { w: number; h: number; length: number } | null {
  if (!p.widths.length) return null
  const fits = p.widths.filter((w) => w <= gap)
  const w = fits.length ? fits[fits.length - 1] : p.widths[0]
  const share = p.widths.length > 1 ? p.widths.indexOf(w) / (p.widths.length - 1) : 1
  const length = p.depths.length ? at(p.depths, share) : 0
  if (p.kind === 'rug') return length ? { w, h: 0, length } : null
  return p.heights.length ? { w, h: at(p.heights, share), length } : null
}

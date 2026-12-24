import type { Product } from './api'
import credits from './credits.json'

export type PhotoName = keyof typeof credits
export const photo = (name: PhotoName) => ({ src: `/photos/${name}.jpg`, credit: credits[name] })

// Colour families, most specific first.
const FAMILIES: [string, RegExp][] = [
  ['white', /white|cream|ivory|beige|oatmeal|marble/],
  ['black', /black|ebony|onyx|espresso/],
  ['grey', /gr[ae]y|charcoal|silver|slate|graphite/],
  ['blue', /blue|navy|teal|indigo|aqua|turquoise/],
  ['green', /green|olive|sage|emerald/],
  ['red', /red|burgundy|orange|rust|terracotta|pink|blush/],
  ['yellow', /yellow|mustard|gold/],
  ['brown', /brown|oak|walnut|wood|natural|cherry|mahogany|pine|tan|cognac|chestnut|honey|maple/],
]

interface Rule { test: RegExp; what: string; any: PhotoName; by?: Partial<Record<string, PhotoName>> }
const RULES: Rule[] = [
  { test: /outdoor conversation|adirondack|patio (sofa|chair|chaise|lounge)|outdoor (sofa|chair|chaise|lounge|club)/, what: 'patio seating', any: 'patio' },
  { test: /patio (dining|table|bar)/, what: 'a patio dining set', any: 'patio-dining' },
  { test: /\brugs?\b/, what: 'a rug', any: 'rug-pattern', by: { blue: 'rug-blue', red: 'rug-red', brown: 'rug-round' } },
  { test: /sofas?\b(?! &)|loveseat|sectional|futon|living room set/, what: 'a sofa', any: 'sofa-grey', by: { blue: 'sofa-blue', green: 'sofa-green', brown: 'sofa-brown', black: 'sofa-black', grey: 'sofa-grey', white: 'sofa-white' } },
  { test: /chandelier|pendant|flush mount/, what: 'a ceiling light', any: 'light-ceiling', by: { brown: 'light-wood', white: 'light-ceiling' } },
  { test: /floor lamp/, what: 'a floor lamp', any: 'lamp-floor', by: { black: 'lamp-floor' } },
  { test: /\blamps?\b/, what: 'a table lamp', any: 'lamp-table' },
  { test: /mirror/, what: 'a wall mirror', any: 'mirror-round', by: { yellow: 'mirror-gold', black: 'mirror-round' } },
  { test: /wall art|picture frame/, what: 'framed wall art', any: 'art' },
  { test: /(accent|throw|decorative) pillow/, what: 'throw pillows', any: 'cushion', by: { green: 'cushion', yellow: 'cushion-yellow' } },
  { test: /curtains & drapes|sheer|curtain panel/, what: 'curtains', any: 'curtains', by: { white: 'curtains' } },
  { test: /nightstand|end table/, what: 'a nightstand', any: 'nightstand-brown', by: { brown: 'nightstand-brown', white: 'nightstand-white', green: 'nightstand-green' } },
  { test: /\bbeds?\b|headboard|daybed/, what: 'a bed', any: 'bed-white', by: { white: 'bed-white', brown: 'bed-brown', black: 'bed-black', grey: 'bed-grey' } },
  { test: /bar stool|counter stool/, what: 'bar stools', any: 'stool-brown', by: { brown: 'stool-brown', white: 'stool-white', black: 'stool-black' } },
  { test: /chair|recliner|glider|rocker/, what: 'a chair', any: 'chair-grey', by: { blue: 'chair-blue', grey: 'chair-grey', red: 'chair-red', brown: 'chair-brown', black: 'chair-black', yellow: 'chair-yellow' } },
  { test: /bookcase|shel(f|ves|ving)/, what: 'a bookcase', any: 'shelf-brown', by: { brown: 'shelf-brown', white: 'shelf-white' } },
  { test: /tv stand|entertainment center/, what: 'a TV stand', any: 'tv-brown', by: { brown: 'tv-brown', white: 'tv-white' } },
  { test: /\bdesks?\b(?!top)/, what: 'a desk', any: 'desk-brown', by: { brown: 'desk-brown', white: 'desk-white' } },
  { test: /coffee|cocktail table/, what: 'a coffee table', any: 'coffee-brown', by: { brown: 'coffee-brown', white: 'coffee-white' } },
  { test: /dining table/, what: 'a dining table', any: 'dining-brown', by: { brown: 'dining-brown', black: 'dining-black' } },
  { test: /dresser|sideboard|buffet|accent chest/, what: 'a chest of drawers', any: 'drawers-brown', by: { brown: 'drawers-brown', white: 'drawers-white', black: 'drawers-black' } },
  { test: /faucet/, what: 'a faucet', any: 'faucet', by: { black: 'faucet' } },
  { test: /bathroom sink/, what: 'a bathroom sink', any: 'sink', by: { white: 'sink' } },
  { test: /plates|dishes|platter|bowls|bakeware|saucepan|colander|dinnerware/, what: 'kitchenware', any: 'kitchen' },
  { test: /\btiles?\b/, what: 'patterned tile', any: 'tile', by: { blue: 'tile' } },
]
const NOT_THESE = /cover|parts|accessor|pulls?\b|knob|linen|hook|shades?\b|bedding|organizer|pet |dog |coffee maker|mattress/

/** A stock photo of the same type of thing, in the same colour where there is one.
 *  The catalogue has no pictures, so this is never the product itself. */
export function photoFor(p: Product) {
  const type = (p.classes[0] ?? p.name).toLowerCase()
  if (NOT_THESE.test(type)) return null
  const rule = RULES.find((r) => r.test.test(type))
  if (!rule) return null
  // Listed colours count first, in order; the name is only a fallback.
  const colour = [...p.colours, p.name.toLowerCase()]
    .map((words) => FAMILIES.find(([family, rx]) => rule.by?.[family] && rx.test(words))?.[0]).find(Boolean)
  return { ...photo(colour ? rule.by![colour]! : rule.any), what: rule.what }
}

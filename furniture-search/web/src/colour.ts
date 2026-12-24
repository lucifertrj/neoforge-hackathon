// Catalogue colour words, most specific first. The drawing is a guide, not a swatch.
const COLOURS: [RegExp, string][] = [
  [/espresso|dark brown|dark walnut|chocolate|coffee|java|wenge/, '#5b4336'],
  [/light brown|natural|oak|maple|pine|birch|tan|caramel|honey|camel|sand/, '#cda878'],
  [/walnut|cherry|mahogany|chestnut|brown|wood|bronze|cognac|copper/, '#94694a'],
  [/charcoal|dark gr[ae]y|slate|graphite|gunmetal/, '#5a656b'],
  [/light gr[ae]y|silver|nickel|chrome|steel|platinum/, '#c6ced1'],
  [/navy|dark blue|indigo/, '#2f4a73'],
  [/teal|turquoise|aqua/, '#5aa7a4'],
  [/light blue|sky/, '#a7c6dc'],
  [/blue/, '#5783ae'],
  [/burgundy|wine|maroon/, '#7f3541'],
  [/red/, '#bd4a42'],
  [/blush|pink|rose/, '#e2aeb0'],
  [/orange|rust|terracotta/, '#d5814c'],
  [/yellow|mustard|gold|brass/, '#dcb14c'],
  [/green|olive|sage|emerald/, '#7c9a72'],
  [/purple|lavender|plum|violet/, '#8d79a8'],
  [/beige|taupe|linen|cream|ivory|oatmeal|champagne/, '#e3d8c4'],
  [/off-white|white|clear|glass|marble/, '#fbfcfb'],
  [/black|ebony|onyx/, '#3d4646'],
  [/gr[ae]y/, '#98a4a6'],
]

export const UNKNOWN = '#dfe8e3'

export function colourOf(words: string[]): string {
  for (const word of words) {
    const match = COLOURS.find(([rx]) => rx.test(word))
    if (match) return match[1]
  }
  return UNKNOWN
}

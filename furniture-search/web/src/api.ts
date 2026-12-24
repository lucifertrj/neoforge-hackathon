export type Label = 'exact' | 'partial' | 'irrelevant'

export interface Product {
  id: number
  name: string
  classes: string[]
  description: string
  rating: number | null
  rating_count: number
  label: Label | null
  kind: string
  widths: number[]
  heights: number[]
  depths: number[]
  colours: string[]
  materials: string[]
  style: string | null
  drawers: number | null
  capacity: number | null
}

export interface SearchResult {
  query: string
  took_ms: number
  labelled_query: boolean
  added: string[]
  results: Product[]
  keyword: { took_ms: number; results: Product[] } | null
}

export interface Search {
  q: string
  type: string
  rating: string
  width: string
  compare: boolean
}

export interface ProductDetail extends Product {
  similar: Product[]
}

async function get<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(path, { signal })
  if (!response.ok) throw new Error(String(response.status))
  return response.json()
}

export function runSearch(s: Search, signal: AbortSignal) {
  const params = new URLSearchParams({ q: s.q, k: '10' })
  if (s.type) params.set('product_class', s.type)
  if (s.rating) params.set('min_rating', s.rating)
  if (s.width) params.set('max_width', s.width)
  if (s.compare) params.set('compare', 'true')
  return get<SearchResult>(`/api/search?${params}`, signal)
}

export const getProduct = (id: number, signal: AbortSignal) => get<ProductDetail>(`/api/products/${id}`, signal)
export const getClasses = () => get<{ name: string; count: number }[]>('/api/classes')

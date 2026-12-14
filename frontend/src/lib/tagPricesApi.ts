import { hydrateNorms, type PriceNorm } from "./priceNorm"
import { request } from "./reach"

// `/preview/tag-prices.json?tag=<tag>`: every member of one tag in one read, from
// eco_mcp_app/tag_prices.py. docs/frontend/tag-prices.md.

export interface TagOffer {
  price: number
  currency: string
  store: string
  norm?: PriceNorm | null
}

export interface TagMember {
  item: string
  /** The recipe graph's display name, so the headline needs no catalog. */
  name: string
  norm?: PriceNorm | null
  /** The cheapest offer on a shelf now, matched to this exact item. */
  offer: TagOffer | null
  quantity: number
  stores: string[]
}

export interface TagPrices {
  tag: string
  /** False when the store shelves could not be read, so nothing is "not on sale". */
  live: boolean
  members: TagMember[]
}

export async function fetchTagPrices(tag: string, signal?: AbortSignal): Promise<TagPrices> {
  const resp = await request(`/preview/tag-prices.json?tag=${encodeURIComponent(tag)}`, { signal })
  if (!resp.ok) {
    throw new Error(`tag prices fetch failed: HTTP ${resp.status}`)
  }
  return hydrateNorms((await resp.json()) as TagPrices)
}

import { request } from "./reach"

// `/preview/item-prices.json?item=<id>` (item_prices.py): every sale price of one item as plain numbers, one group per source and cycle, newest cycle first. No names ride along. Loaded when the reader asks, apart from the item pivot, so a first visit never carries it.

export interface PriceGroup {
  /** The cycle number, or null when the server could not name it. */
  cycle: number | null
  /** `live` is the current cycle's trade ledger, `history` the #eco-trades record of earlier sales. */
  source: "live" | "history"
  /** Trades the source holds for the item, priced or not. */
  tradeCount: number
  /** Unit prices, newest first. */
  prices: number[]
}

export interface ItemPrices {
  fetchedAtISO: string
  item: string
  groups: PriceGroup[]
  total: number
  /** Older live trades merged into hourly rollups, which carry no item or price. */
  rollupTrades: number
}

export async function fetchItemPrices(item: string, signal?: AbortSignal): Promise<ItemPrices> {
  const resp = await request(`/preview/item-prices.json?item=${encodeURIComponent(item)}`, { signal })
  if (!resp.ok) {
    throw new Error(`item prices fetch failed: HTTP ${resp.status}`)
  }
  const body = (await resp.json()) as ItemPrices
  if (!body || !Array.isArray(body.groups)) throw new Error("item prices fetch failed: no price groups")
  return body
}

import { hydrateNorms, type PriceNorm } from "./priceNorm"
import { request } from "./reach"

// Typed clients for the item directory (/preview/items.json, ItemIndex.to_dict() from eco_mcp_app/items.py: every item ever bought / sold / crafted) and the per-item pivot (/preview/item.json?item=<id>, ItemPivot.to_dict(): every trade and crafting event on one item id, newest first). Party / crafter ids are already joined to names (falling back to "Citizen #<id>").

export interface ItemStat {
  /** What it usually goes for, from past cycles. Absent when the server sent no norms. */
  norm?: PriceNorm | null
  item: string
  tradeCount: number
  tradeVolume: number
  craftCount: number
  /** Listed only for its usual price: past cycles sold it, this cycle has not touched it. */
  pastOnly?: boolean
}

export interface ItemIndex {
  fetchedAtISO: string
  sourceBaseUrl: string
  totalItems: number
  items: ItemStat[]
  warnings: string[]
}

export interface ItemTrade {
  norm?: PriceNorm | null
  tradeType: string
  time: number
  day: number
  buyer: string
  seller: string
  shopOwner: string
  item: string
  quantity: number
  currency: string
  currencyAmount: number
  unitPrice: number | null
  store: string
  location: string
  direction: string
  /** How many events a rolled-up row stands for. Absent on payloads that predate it. */
  eventCount?: number
}

export interface ItemCraft {
  actionType: string
  time: number
  day: number
  citizen: string
  station: string
  quantity: number
}

// One row of the merged, compressed, reverse-chrono feed. A run of
// identical consecutive events collapses to one row: `runCount` is how many
// folded, `quantity` / `currencyAmount` are summed, `time` / `day` are the
// newest in the run, `spanSeconds` is how long the run took.
export interface ItemFeedRow {
  norm?: PriceNorm | null
  kind: "craft" | "trade"
  time: number
  day: number
  actor: string
  actionType: string
  station: string
  quantity: number
  buyer: string
  seller: string
  currency: string
  unitPrice: number | null
  currencyAmount: number
  runCount: number
  spanSeconds: number
}

export interface ItemShelfOffer {
  norm?: PriceNorm | null
  store: string
  owner: string
  price: number | null
  quantity: number | null
  currency: string
  source: string
}

export interface ItemShelfSide {
  storeCount: number
  totalQuantity: number
  offers: ItemShelfOffer[]
  capped: boolean
}

export interface ItemCrafter {
  name: string
  quantity: number
  events: number
}

export interface ItemSummary {
  crafters: ItemCrafter[]
  supply: ItemShelfSide
  demand: ItemShelfSide
  live: boolean
}

export interface ItemPivot {
  /** Historical price norm for this item, shared by its feed and offers. */
  norm?: PriceNorm | null
  fetchedAtISO: string
  sourceBaseUrl: string
  item: string
  trades: ItemTrade[]
  crafts: ItemCraft[]
  feed: ItemFeedRow[]
  feedTruncated: boolean
  summary: ItemSummary
  worldClockS: number | null
  /** Its usual sales in one past cycle, null when no earlier cycle sold it. Picks the page's layout. */
  typicalCycleSales?: number | null
  tradeCount: number
  tradeVolume: number
  craftCount: number
  craftQuantity: number
  warnings: string[]
}

export async function fetchItemIndex(signal?: AbortSignal): Promise<ItemIndex> {
  const resp = await request("/preview/items.json", { signal })
  if (!resp.ok) {
    throw new Error(`item index fetch failed: HTTP ${resp.status}`)
  }
  return hydrateNorms((await resp.json()) as ItemIndex)
}

export async function fetchItemPivot(item: string, signal?: AbortSignal): Promise<ItemPivot> {
  const resp = await request(`/preview/item.json?item=${encodeURIComponent(item)}`, { signal })
  if (!resp.ok) {
    throw new Error(`item pivot fetch failed: HTTP ${resp.status}`)
  }
  return hydrateNorms((await resp.json()) as ItemPivot)
}

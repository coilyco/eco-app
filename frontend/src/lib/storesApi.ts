// Typed client for the store & trader directory (/preview/stores.json): StoreDirectory.to_dict() from eco_mcp_app/stores.py, the trades ledger folded into one row per store and one per trader. Party ids are already joined to names. Resolves to null on a missing / failing endpoint so /trade degrades panel-by-panel.

import { fetchJsonOrNull } from "./api"
import type { PriceNorm } from "./priceNorm"

export interface StoreItemRow {
  norm?: PriceNorm | null
  item: string
  pretty: string
  tradeCount: number
  volume: number
  quantity: number
  avgUnitPrice: number | null
}

export interface StoreProfile {
  storeKey: string
  label: string
  owner: string
  ownerId: string
  location: string
  storeObject: string
  storeObjectPretty: string
  tradeCount: number
  totalVolume: number
  sellCount: number
  buyCount: number
  uniqueCounterparties: number
  lastDay: number
  // [currency, volume]
  currencies: Array<[string, number]>
  topItems: StoreItemRow[]
  topCounterparties: string[]
}

export interface TraderProfile {
  name: string
  citizenId: string
  tradeCount: number
  totalVolume: number
  sellVolume: number
  buyVolume: number
  uniqueCounterparties: number
  lastDay: number
  storesOperated: Array<Record<string, unknown>>
  topSells: StoreItemRow[]
  topBuys: StoreItemRow[]
}

export interface StoreDirectory {
  view: string
  fetchedAtISO: string
  sourceBaseUrl: string
  totalTrades: number
  perTypeCounts: Record<string, number>
  stores: StoreProfile[]
  traders: TraderProfile[]
  totalStores: number
  totalTraders: number
  warnings: string[]
}

export async function fetchStores(signal?: AbortSignal): Promise<StoreDirectory | null> {
  // limit=0: the SPA renders the full set. The bounded default exists for MCP callers, who have a response cap.
  const body = await fetchJsonOrNull<StoreDirectory>(
    "/preview/stores.json?limit=0",
    signal,
  )
  if (!body || !Array.isArray(body.stores)) return null
  return body
}

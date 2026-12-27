import type { PriceGroup } from "./itemPricesApi"

export interface PriceRow {
  price: number
  /** The group's label, e.g. "cycle 16". */
  cycle: string
}

export interface Bin {
  low: number
  high: number
  count: number
}

export const PRICE_PAGE_SIZE = 100
export const HISTOGRAM_BINS = 24

export function cycleLabel(group: PriceGroup): string {
  return group.cycle === null ? "this cycle" : `cycle ${group.cycle}`
}

export function groupKey(group: PriceGroup): string {
  return `${group.source}-${group.cycle ?? "none"}`
}

/** Every price of the chosen groups, in the order the server sent them. An empty key is all of them. */
export function priceRows(groups: PriceGroup[], key: string): PriceRow[] {
  return groups
    .filter((g) => !key || groupKey(g) === key)
    .flatMap((g) => g.prices.map((price) => ({ price, cycle: cycleLabel(g) })))
}

/** Equal-width bins from the lowest price to the highest, each holding its count. The top price lands in the last bin. All-equal prices make one bin. */
export function histogram(prices: number[], bins = HISTOGRAM_BINS): Bin[] {
  if (prices.length === 0) return []
  let min = prices[0]
  let max = prices[0]
  for (const p of prices) {
    if (p < min) min = p
    if (p > max) max = p
  }
  if (min === max) return [{ low: min, high: max, count: prices.length }]
  const width = (max - min) / bins
  const out: Bin[] = Array.from({ length: bins }, (_, i) => ({ low: min + i * width, high: min + (i + 1) * width, count: 0 }))
  for (const p of prices) out[Math.min(bins - 1, Math.floor((p - min) / width))].count += 1
  return out
}

export function pagesFor(count: number, size = PRICE_PAGE_SIZE): number {
  return Math.max(1, Math.ceil(count / size))
}

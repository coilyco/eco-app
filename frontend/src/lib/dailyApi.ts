// The `/daily` page's data: one server day of the cycle (COI-4536, docs/daily.md).
import type { PriceNorm } from "./priceNorm"
import { request } from "./reach"

export interface NamedItem {
  item: string
  pretty: string
}

export interface PriceMove extends NamedItem {
  price: number
  typical: number
  ratio: number
  trades: number
  norm?: PriceNorm | null
}

/** `known` is false once older rows have merged and "first time" cannot be told. */
export interface FirstTimers {
  known: boolean
  count: number | null
  names: string[]
}

export interface DailyReport {
  day: number
  today: number
  cycle: number | null
  closed: boolean
  /** `saved` is the committed copy of a day whose detail the server has merged. */
  source: "live" | "saved" | "partial" | "aged-out"
  fetchedAtISO: string
  trades: {
    count: number
    rolledUp: number
    units: number
    items: number
    people: number
    shops: number
    volume: { currency: string; amount: number }[]
  } | null
  topItems: (NamedItem & { trades: number; units: number })[]
  moves: { currency: string | null; rows: PriceMove[]; typicalIsOtherCycle: boolean }
  newShops: FirstTimers | null
  newSellers: FirstTimers | null
  crafted: {
    count: number
    unattributed: number
    items: (NamedItem & { count: number })[]
    firstMade: { known: boolean; count: number | null; items: NamedItem[] }
  } | null
  /** Null on any day but today, and when buy orders could not be read. */
  wanted: (NamedItem & { quantity: number; buyers: number })[] | null
  warnings: string[]
}

export type DailyAnswer =
  | { kind: "report"; report: DailyReport }
  /** The day is not part of this cycle, in the server's words. */
  | { kind: "no-such-day"; message: string }

/** A `?day=` value the server will take: a whole number from 1. */
export function parseDay(raw: string | null): number | null | "invalid" {
  if (raw === null || raw.trim() === "") return null
  return /^[1-9]\d{0,3}$/.test(raw.trim()) ? Number(raw) : "invalid"
}

export async function fetchDaily(day: number | null, signal?: AbortSignal): Promise<DailyAnswer> {
  const url = day === null ? "/preview/daily.json" : `/preview/daily.json?day=${day}`
  const reply = await request(url, { signal })
  if (reply.status === 404) {
    const body = (await reply.json().catch(() => null)) as { error?: string } | null
    // A 404 without the server's words is a missing route, not a missing day.
    if (body?.error) return { kind: "no-such-day", message: body.error }
  }
  if (!reply.ok) throw new Error(`daily answered ${reply.status}`)
  return { kind: "report", report: (await reply.json()) as DailyReport }
}

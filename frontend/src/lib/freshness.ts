// Refresh contracts for every SPA data plane. A plane is `live` (polls), `manual` (a refresh control, no timer), or `static` (cannot advance in a session).
// `unknown` is rendered as such: an honest "we do not know" beats a timestamp we cannot stand behind.
// Cadences live here so tests assert behaviour rather than restating the constants.

export type RefreshMode = "live" | "manual" | "static"

export interface RefreshContract {
  mode: RefreshMode
  pollMs?: number
  /** How long after a load the data counts as possibly stale. Undefined means the cadence is genuinely unknown. */
  staleAfterMs?: number
  rationale: string
}

const SECOND = 1000
const MINUTE = 60 * SECOND

// Server-side caches bound how fresh a poll can possibly be, so polling faster
// than the cache TTL only burns requests. These mirror the backend TTLs:
// trades/civics 60s, currency 45s, climate/world per-fetch.
export const LIVE_POLL_MS = 2 * MINUTE
export const SLOW_POLL_MS = 5 * MINUTE

export const REFRESH_CONTRACTS = {
  status: {
    mode: "live",
    // 60s. Online player counts move fastest and /info is cheap.
    pollMs: MINUTE,
    staleAfterMs: 5 * MINUTE,
    rationale: "Online players and the meteor countdown change continuously.",
  },
  world: {
    mode: "live",
    pollMs: LIVE_POLL_MS,
    staleAfterMs: 2 * LIVE_POLL_MS,
    rationale:
      "Pollution and world activity advance with play. This is the plane eco-app#184 " +
      "found frozen for 12 hours.",
  },
  climate: {
    mode: "live",
    pollMs: LIVE_POLL_MS,
    staleAfterMs: 2 * LIVE_POLL_MS,
    rationale: "CO2, temperature and sea level advance with the simulation.",
  },
  daily: {
    mode: "live",
    pollMs: LIVE_POLL_MS,
    staleAfterMs: 2 * LIVE_POLL_MS,
    rationale: "Today's page grows as players trade and craft.",
  },
  trades: {
    mode: "live",
    pollMs: LIVE_POLL_MS,
    staleAfterMs: 2 * LIVE_POLL_MS,
    rationale: "Players trade continuously, so the ledger grows during a session.",
  },

  civics: {
    mode: "manual",
    staleAfterMs: 15 * MINUTE,
    rationale: "Elections and settlements move on human timescales, not per-minute.",
  },
  crafting: {
    mode: "manual",
    staleAfterMs: 15 * MINUTE,
    rationale: "Crafting totals accumulate steadily, and a stale read misleads nobody in minutes.",
  },
  jobs: {
    mode: "manual",
    staleAfterMs: 15 * MINUTE,
    rationale: "Specialty holders change only when someone levels, and few do within a session.",
  },
  labor: {
    mode: "manual",
    staleAfterMs: 5 * MINUTE,
    rationale:
      "Work orders fill and finish as players craft, but the mod holds its scan for 30 seconds " +
      "and the server for 60, so a Refresh button beats a timer that re-walks the world.",
  },
  logistics: {
    mode: "manual",
    staleAfterMs: 15 * MINUTE,
    rationale:
      "Live shelf offers change with play, but the arbitrage and supply-gap boards are read " +
      "to make a decision, then acted on. A timer would move the answer mid-read.",
  },
  food: {
    mode: "manual",
    staleAfterMs: 15 * MINUTE,
    rationale: "Food and nutrition signals follow crafting output, which accrues slowly.",
  },
  stores: {
    mode: "manual",
    staleAfterMs: 15 * MINUTE,
    rationale: "Shelf contents change with play, but a shopper re-checks deliberately.",
  },
  market: {
    mode: "manual",
    staleAfterMs: 15 * MINUTE,
    rationale: "Per-item price history moves with the ledger, on the same slow cadence.",
  },
  trade: {
    mode: "live",
    pollMs: LIVE_POLL_MS,
    staleAfterMs: 2 * LIVE_POLL_MS,
    rationale:
      "Composes market, stores, logistics and the ledger. The ledger is live, " +
      "and this is the page a trader leaves open while deciding, so the whole " +
      "board keeps up rather than going quietly stale under them.",
  },

  // Composite planes. A page that fans out to several sources refreshes them
  // together, because a summary stitched from reads minutes apart is worse
  // than one that is uniformly a few minutes old. The contract is the
  // fastest-moving member's.
  shopCheck: {
    mode: "manual",
    staleAfterMs: 15 * MINUTE,
    rationale: "Composes stores and market, both manual on the same cadence.",
  },
  region: {
    mode: "manual",
    staleAfterMs: 15 * MINUTE,
    rationale: "Species populations are sampled on a slow server cadence.",
  },
  replay: {
    mode: "manual",
    staleAfterMs: 15 * MINUTE,
    rationale: "The replay log appends as events happen, but is browsed historically.",
  },

  recipes: {
    mode: "static",
    rationale: "The recipe graph is a vendored build artifact that changes on deploy.",
  },
  items: {
    mode: "static",
    rationale: "The item catalogue is fixed for a server build.",
  },
  laws: {
    mode: "static",
    rationale: "The law catalog and its cards are mounted at deploy and change only with a new deploy.",
  },
  species: {
    mode: "static",
    rationale: "Taxonomy and wiki text are external reference data on a 7-day cache.",
  },
  map: {
    mode: "static",
    rationale:
      "Biome rasters change when the terrain does, which is a reload-worthy event " +
      "rather than a per-minute one.",
  },
  priceHistory: {
    mode: "static",
    rationale: "Cycle-relative price history is closed for past cycles.",
  },
} as const satisfies Record<string, RefreshContract>

export type PlaneName = keyof typeof REFRESH_CONTRACTS

export function contractFor(plane: PlaneName): RefreshContract {
  return REFRESH_CONTRACTS[plane]
}

/** How the page describes its own freshness. `loadedAt` is browser load age, not the age of the observation: the backend cache and game sampling sit in between. A payload's own `fetchedAtISO` goes in `observedAt` and both are shown. */
export function describeFreshness(
  plane: PlaneName,
  loadedAt: number | null,
  now: number,
): string {
  const contract = contractFor(plane)
  if (loadedAt === null) return "not loaded yet"
  const ageMs = Math.max(0, now - loadedAt)
  const age = formatAge(ageMs)
  if (contract.mode === "static") {
    return `loaded ${age} ago (this data does not change while the page is open)`
  }
  if (contract.staleAfterMs === undefined) {
    return `loaded ${age} ago (not sure how often this updates, reload to be sure)`
  }
  if (ageMs > contract.staleAfterMs) {
    return contract.mode === "live"
      ? `last updated ${age} ago (it stopped updating, reload the page)`
      : `loaded ${age} ago (may be out of date, refresh to update)`
  }
  return contract.mode === "live" ? `updated ${age} ago` : `loaded ${age} ago`
}

export function isStale(plane: PlaneName, loadedAt: number | null, now: number): boolean {
  const contract = contractFor(plane)
  if (loadedAt === null || contract.staleAfterMs === undefined) return false
  return now - loadedAt > contract.staleAfterMs
}

export function formatAge(ms: number): string {
  const seconds = Math.round(ms / SECOND)
  if (seconds < 60) return `${seconds}s`
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `${minutes}m`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `${hours}h`
  return `${Math.round(hours / 24)}d`
}

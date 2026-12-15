import { request } from "./reach"
// Typed client for the biodiversity + ecoregion match card (/preview/get_region.json): ecoregion.build_payload() from eco_mcp_app/ecoregion.py. Biome colors are chosen server-side so the SPA donut and the in-chat MCP card read identically.

export interface Biome {
  name: string
  display: string
  // Raw % of total world area (does NOT sum to 100 — see unclassifiedPercent).
  percent: number
  // Share of *classified* biome area; the donut slices sum these to 100%.
  sharePercent: number
  color: string
  // True for the two derived water slices (coastal/shallow sea, fresh water) appended server-side. Not real biome layers, so they carry no raster and do not hover-highlight.
  isWater?: boolean
}

export interface EcoregionMatch {
  name: string
  description: string
  similarity: number
}

export interface DriftRow {
  name: string
  first: number
  latest: number
  // (latest - first) / first. null when the species grew from a zero
  // baseline (fromZero=true) — an infinite delta the payload can't carry.
  deltaRel: number | null
  fromZero: boolean
}

export interface Drift {
  boom: DriftRow[]
  bust: DriftRow[]
  speciesSeen: number
  speciesWithDrift: number
}

export type SpeciesRiskState =
  | "at_risk"
  | "declining"
  | "recovering"
  // Recent window up past the same 15% band `declining` uses.
  | "growing"
  | "stable"
  | "naturally_sparse"
  | "insufficient"
  | "stale"
  | "missing"

export interface SpeciesRiskRow {
  name: string
  state: SpeciesRiskState
  warning: boolean
  reason: string
  current: number | null
  changeAbs: number | null
  changePct: number | null
  recentChangePct: number | null
  observedPeak: number | null
  firstTime: number | null
  latestTime: number | null
  recentFromTime: number | null
  observationSeconds: number | null
  sampleCount: number
  freshness: "current" | "stale" | "missing"
}

export interface SpeciesRisk {
  sourceState: "available" | "insufficient" | "unavailable"
  threshold: {
    currentPeakRatio: number
    cycleDeclinePct: number
    recentDeclinePct: number
    minSamples: number
    minObservationSeconds: number
    staleLagSeconds: number
    description: string
  }
  counts: Record<string, number>
  atRiskCount: number
  species: SpeciesRiskRow[]
}

export interface EcoregionSnapshot {
  view: "eco_ecoregion"
  sourceUrl: string
  biomes: Biome[]
  // % of world area with no named biome layer (mountains, shoreline,
  // transitional terrain). biomes' raw percents + this ≈ 100.
  unclassifiedPercent: number
  rawSumPercent: number
  classifiedPercent: number
  ecoregionMatches: EcoregionMatch[]
  drift: Drift
  speciesRisk: SpeciesRisk
  // False when the admin exporter token is unconfigured or the server
  // rejected it — the drift strip then renders an empty state.
  adminAvailable: boolean
}

export async function fetchEcoregion(signal?: AbortSignal): Promise<EcoregionSnapshot> {
  const resp = await request("/preview/get_region.json", { signal })
  if (!resp.ok) {
    throw new Error(`ecoregion fetch failed: HTTP ${resp.status}`)
  }
  return (await resp.json()) as EcoregionSnapshot
}

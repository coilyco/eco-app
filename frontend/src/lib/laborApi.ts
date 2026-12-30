import { request } from "./reach"
// Typed client for /preview/labor-board.json: LaborBoard payload from eco_mcp_app/labor_board.py.
// It folds the jobs mod's /api/v1/labor-board, /towns and /skills (mods/jobs/docs/labor-board-towns.md).
// A source that did not answer is `available: false` with a warning, so "no towns" is never a failed read.

export interface Spot {
  x: number
  y: number
  z: number
}

export interface SkillNeed {
  name: string
  level: number
}

export interface LaborOrder {
  tableId: number | null
  recipe: string
  table: string
  owner: string | null
  laborLeft: number
  laborTotal: number
  requiredSkills: SkillNeed[]
  location: Spot | null
  nearestTown: string | null
}

export interface GapHolder {
  name: string
  level: number
  /** Null when the player is in no town. */
  town: string | null
  active: boolean
}

export interface TownGap {
  skill: string
  holders: GapHolder[]
  holderCount: number
  townlessCount: number
}

export interface Town {
  name: string
  location: Spot | null
  active: boolean
  citizenCount: number
  citizens: { name: string; specialties: SkillNeed[] }[]
  missing: TownGap[]
}

export interface LaborPlayer {
  name: string
  town: string | null
  active: boolean
  specialties: SkillNeed[]
}

export interface LaborBoard {
  fetchedAtISO: string
  warnings: string[]
  available: { orders: boolean; towns: boolean; skills: boolean }
  orders: LaborOrder[]
  towns: Town[]
  players: LaborPlayer[]
}

export async function fetchLaborBoard(signal?: AbortSignal): Promise<LaborBoard> {
  const resp = await request("/preview/labor-board.json", { signal })
  if (!resp.ok) throw new Error(`labor board fetch failed: HTTP ${resp.status}`)
  return (await resp.json()) as LaborBoard
}

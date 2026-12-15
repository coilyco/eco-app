import { request } from "./reach"
// Typed client for the crafting atlas (/preview/get_crafting_atlas.json).
// byCitizen carries display names joined from the jobs mod's /api/v1/citizens, falling back to "Citizen #<id>".
// Produced items are split into two boards: byCrafted counts crafting iterations from per-event ItemCraftedAction rows, byGathered counts harvest/chop/dig events (their raw Count is biomass magnitude, so summing it buried player crafting under plant biomass).
// The server rolls craft events older than its detail window into per-citizen hourly aggregates whose item/station labels are unreliable, so those rows are excluded from the item and station boards and surfaced via rollupEvents / rollupIterations. The citizen boards keep them: the citizen is the rollup's grouping key.
// Two citizen boards carry two units: byCitizen counts events, matching get_world.byCitizen, while byCitizenIterations weighs crafts by Count and can exceed totalEvents, so label it wherever shown.
// byMiner is the one mining board: DigOrMine rows per player. It is null when the DigOrMine exporter was not fetched, and optional here because the page does not render it yet.

export interface CraftingAtlas {
  fetchedAtISO: string
  sourceBaseUrl: string
  totalEvents: number
  byCrafted: Array<[string, number]>
  byGathered: Array<[string, number]>
  byStation: Array<[string, number]>
  byCitizen: Array<[string, number]>
  byCitizenIterations: Array<[string, number]>
  byMiner?: Array<[string, number]> | null
  byMinerNote?: string
  flows: Array<[string, string, number]>
  perActionCounts: Record<string, number>
  rollupEvents: number
  rollupIterations: number
  warnings: string[]
}

export async function fetchCraftingAtlas(signal?: AbortSignal): Promise<CraftingAtlas> {
  // limit=0: the SPA renders the full set. The bounded default exists for MCP callers, who have a response cap.
  const resp = await request("/preview/get_crafting_atlas.json?limit=0", { signal })
  if (!resp.ok) {
    throw new Error(`crafting atlas fetch failed: HTTP ${resp.status}`)
  }
  return (await resp.json()) as CraftingAtlas
}

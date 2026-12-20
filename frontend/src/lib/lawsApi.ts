import { request } from "./reach"

// One law shape from the eco-ops law catalog, as /preview/laws.json serves it (COI-5676).
// Only what the law says and does: no credits, sources or counts.
export interface CatalogLaw {
  key: string
  rank: number | null
  title: string
  kinds: string[]
  trigger: string[]
  condition: string[]
  effect: string[]
  lawText: string
  variations: string[]
  guard: string | null
  // The card eco-ops render_law.py drew at deploy time, or null when none was drawn.
  card: string | null
}

export async function fetchLaws(signal?: AbortSignal): Promise<CatalogLaw[]> {
  const response = await request("/preview/laws.json", { signal })
  if (!response.ok) throw new Error(`law catalog fetch failed: HTTP ${response.status}`)
  return ((await response.json()) as { laws: CatalogLaw[] }).laws
}

import { fetchWorld } from "../lib/worldApi"
import { useFreshData } from "../lib/useFreshData"

export interface WorldPulse {
  events: number
  topCategory: string | null
}

// Goes through the shared refresh contract, so a homepage badge on a `live` plane keeps up. Best-effort: any failure leaves the badge absent.

export function useWorldPulse(): WorldPulse | null {
  const { data } = useFreshData("world", async (signal): Promise<WorldPulse | null> => {
    try {
      const world = await fetchWorld(signal)
      if (!world) return null
      return { events: world.totalEvents, topCategory: world.categories[0]?.label ?? null }
    } catch {
      return null
    }
  })
  return data ?? null
}

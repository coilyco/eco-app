import { fetchCraftingAtlas } from "../lib/craftingApi"
import { useFreshData } from "../lib/useFreshData"

export interface CraftingPulse {
  crafts: number
  topItem: string | null
}

// Goes through the shared refresh contract, so a homepage badge on a `live` plane keeps up. Best-effort: any failure leaves the badge absent.

export function useCraftingPulse(): CraftingPulse | null {
  const { data } = useFreshData("crafting", async (signal): Promise<CraftingPulse | null> => {
    try {
      const atlas = await fetchCraftingAtlas(signal)
      if (atlas.totalEvents === 0) return null
      return { crafts: atlas.totalEvents, topItem: atlas.byCrafted?.[0]?.[0] ?? null }
    } catch {
      return null
    }
  })
  return data ?? null
}

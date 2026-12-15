import { fetchClimate } from "../lib/climateApi"
import { useFreshData } from "../lib/useFreshData"

export interface ClimatePulse {
  status: string
  co2Ppm: number | null
}

// Goes through the shared refresh contract, so a homepage badge on a `live` plane keeps up. Best-effort: any failure leaves the badge absent.

export function useClimatePulse(): ClimatePulse | null {
  const { data } = useFreshData("climate", async (signal): Promise<ClimatePulse | null> => {
    try {
      const snapshot = await fetchClimate(signal)
      if (snapshot.status === "unknown" && snapshot.co2.current === null) return null
      return { status: snapshot.status, co2Ppm: snapshot.co2.current }
    } catch {
      return null
    }
  })
  return data ?? null
}

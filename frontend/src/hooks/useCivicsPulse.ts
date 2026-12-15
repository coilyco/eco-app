import { fetchCivics } from "../lib/civicsApi"
import { useFreshData } from "../lib/useFreshData"

export interface CivicsPulse {
  events: number
  turnoutPct: number | null
}

// Goes through the shared refresh contract, so a homepage badge on a `live` plane keeps up. Best-effort: any failure leaves the badge absent rather than surfacing an error.

export function useCivicsPulse(): CivicsPulse | null {
  const { data } = useFreshData("civics", async (signal): Promise<CivicsPulse | null> => {
    try {
      const report = await fetchCivics(signal)
      // A null count means the exporters could not be read, so there is no
      // measurement to badge — same outcome as a genuinely quiet server, but
      // for a different reason.
      if (report.totalEvents === null || report.totalEvents === 0) return null
      return {
        events: report.totalEvents,
        turnoutPct: report.turnoutRate !== null ? Math.round(report.turnoutRate * 100) : null,
      }
    } catch {
      return null
    }
  })
  return data ?? null
}

import { fetchMarket } from "../lib/marketApi"
import { useFreshData } from "../lib/useFreshData"

export interface TradePulse {
  markets: number
  totalVolume: number
}

// Goes through the shared refresh contract, so a homepage badge on a `live` plane keeps up. Best-effort: any failure leaves the badge absent.

export function useTradePulse(): TradePulse | null {
  const { data } = useFreshData("market", async (signal): Promise<TradePulse | null> => {
    try {
      const market = await fetchMarket(signal)
      if (!market) return null
      return {
        markets: market.markets.length,
        totalVolume: market.markets.reduce((sum, m) => sum + m.totalVolume, 0),
      }
    } catch {
      return null
    }
  })
  return data ?? null
}

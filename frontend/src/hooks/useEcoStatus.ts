import { fetchEcoStatus, type EcoStatus } from "../lib/api"
import { useFreshData } from "../lib/useFreshData"

export interface EcoStatusState {
  status: EcoStatus | null
  error: string | null
  loading: boolean
  loadedAt: number | null
  refreshing: boolean
  refreshError: string | null
  unreachable: boolean
  refresh: () => void
}

// Fetch the live server snapshot and keep it fresh. The page stays useful when the game server is unreachable: callers get `error` and render a degraded snapshot instead of breaking the hero/CTA shell. A refresh failure does not blank data already on screen.
export function useEcoStatus(server = ""): EcoStatusState {
  const { data, error, loading, loadedAt, refreshing, refreshError, unreachable, refresh } =
    useFreshData("status", (signal) => fetchEcoStatus(server, signal), [server])
  return { status: data, error, loading, loadedAt, refreshing, refreshError, unreachable, refresh }
}

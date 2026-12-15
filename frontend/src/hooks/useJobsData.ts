import { fetchJobsData, type JobsData } from "../lib/jobsApi"
import { useFreshData } from "../lib/useFreshData"

export interface JobsState {
  data: JobsData | null
  error: string | null
  loading: boolean
  loadedAt: number | null
  refreshing: boolean
  refreshError: string | null
  unreachable: boolean
  refresh: () => void
}

// Skills change on the minutes-to-hours scale, so the `jobs` contract is `manual`: no poll, but a Refresh control and a visible age.
export function useJobsData(): JobsState {
  const { data, error, loading, loadedAt, refreshing, refreshError, unreachable, refresh } =
    useFreshData("jobs", fetchJobsData)
  return { data, error, loading, loadedAt, refreshing, refreshError, unreachable, refresh }
}

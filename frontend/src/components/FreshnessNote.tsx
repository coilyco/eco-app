import { useEffect, useState } from "react"

import { contractFor, describeFreshness, isStale, type PlaneName } from "../lib/freshness"
import { Unreachable } from "../lib/reach"

// The user-visible half of the refresh contract. Every page that fetches shows one:
//
//   live    "updated 40s ago"                     (and re-renders as it ages)
//   manual  "loaded 3m ago · Refresh"
//   static  "loaded 5m ago (this data does not change while the page is open)"
//
// A `live` plane aged past its stale window says so plainly rather than looking current.

interface Props {
  plane: PlaneName
  loadedAt: number | null
  refreshing?: boolean
  refreshError?: string | null
  onRefresh?: () => void
  /** The payload's own `fetchedAtISO`. Shown separately from browser load age: backend fetch time is not source observation time. */
  observedAtISO?: string | null
}

// How often the age caption re-renders. Independent of the poll cadence: the
// caption has to keep ageing even on a `manual` plane that never refetches.
const TICK_MS = 15_000

export default function FreshnessNote({
  plane,
  loadedAt,
  refreshing = false,
  refreshError = null,
  onRefresh,
  observedAtISO = null,
}: Props) {
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), TICK_MS)
    return () => clearInterval(timer)
  }, [])

  const contract = contractFor(plane)
  const stale = isStale(plane, loadedAt, now)

  return (
    <p
      className={stale ? "freshness-note freshness-note-stale" : "freshness-note"}
      data-testid={`freshness-${plane}`}
      data-stale={stale ? "true" : "false"}
    >
      <span data-testid={`freshness-age-${plane}`}>
        {describeFreshness(plane, loadedAt, now)}
      </span>
      {refreshing && <span className="freshness-spinner"> · updating…</span>}
      {contract.mode !== "static" && onRefresh && (
        <>
          {" · "}
          <button
            type="button"
            className="freshness-refresh"
            onClick={onRefresh}
            disabled={refreshing}
            data-testid={`freshness-refresh-${plane}`}
          >
            Refresh
          </button>
        </>
      )}
      {observedAtISO && (
        <span className="freshness-observed" data-testid={`freshness-observed-${plane}`}>
          {" · server data from "}
          {observedAtISO}
        </span>
      )}
      {refreshError && (
        <span className="freshness-error" data-testid={`freshness-error-${plane}`}>
          {refreshError === new Unreachable().message
            ? " · could not reach the server, still showing the last data that loaded"
            : " · could not refresh, still showing the last data that loaded"}
        </span>
      )}
    </p>
  )
}

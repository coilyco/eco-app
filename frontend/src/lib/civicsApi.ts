import { request } from "./reach"
// Typed client for the civics & governance report (/preview/civics.json): CivicsReport.to_dict() from eco_mcp_app/civics.py, the history + trend half of the governance surface, folded from the civic action exporters and a handful of daily-count series.
// Acting citizens are already joined to names. An id the jobs-mod citizens join misses comes back as null with the raw id in the matching `*Id` field, never as a "Citizen #<id>" person, because some of those ids were election titles rather than people.
// Current-state titles and active laws live on the sibling get_government / /server surface: the action stream cannot derive laws-in-effect.

export interface ElectionEvent {
  subject: string | null
  subjectId: string | null
  proposer: string | null
  proposerId: string | null
  day: number
}

export interface OutcomeEvent {
  subject: string | null
  subjectId: string | null
  winner: string | null
  winnerId: string | null
  day: number
}

export interface DemographicEvent {
  name: string | null
  nameId: string | null
  day: number
  kind: "joined" | "left"
  settlement: string | null
  settlementId: string | null
}

export interface SettlementEvent {
  subject: string | null
  subjectId: string | null
  founder: string | null
  founderId: string | null
  day: number
  kind: "settlement" | "foundation" | "homestead"
}

// A scalar is null when its exporter could not be read, and a number when the
// exporter answered — including a real zero. `unavailableActions` names the
// exporters behind every null.
export interface CivicsReport {
  fetchedAtISO: string
  sourceBaseUrl: string
  totalEvents: number | null
  perActionCounts: Record<string, number>
  electionsStarted: number | null
  electionsWon: number | null
  electionsLost: number | null
  votesCast: number | null
  abstentions: number | null
  turnoutRate: number | null
  recentElections: ElectionEvent[]
  recentOutcomes: OutcomeEvent[]
  topVoters: Array<[string, number]>
  // Event counts, which reconcile with perActionCounts. The exporter repeats
  // identical rows, so these are not a headcount — use the distinct counts
  // below for people.
  citizensGained: number | null
  citizensLost: number | null
  distinctCitizensGained: number | null
  distinctCitizensLost: number | null
  netDistinctCitizens: number | null
  duplicateDemographicEvents: number
  demographicsNote: string
  netCitizens: number | null
  residencyMoves: number | null
  demographicChanges: number | null
  recentDemographics: DemographicEvent[]
  settlementsFounded: number | null
  // Staked foundations, which may never become settlements. Counted apart from foundings.
  settlementFoundationsPlaced: number | null
  homesteadsStarted: number | null
  recentSettlements: SettlementEvent[]
  // series name -> [[day, value], ...]
  trend: Record<string, Array<[number, number]>>
  adminAvailable: boolean
  unavailableActions: string[]
  measurementNote: string
  warnings: string[]
}

export async function fetchCivics(signal?: AbortSignal): Promise<CivicsReport> {
  // limit=0: the SPA renders the full set. The bounded default exists for MCP callers, who have a response cap.
  const resp = await request("/preview/civics.json?limit=0", { signal })
  if (!resp.ok) {
    throw new Error(`civics report fetch failed: HTTP ${resp.status}`)
  }
  return (await resp.json()) as CivicsReport
}

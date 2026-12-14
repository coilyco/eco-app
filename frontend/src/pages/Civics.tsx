import Card from "../components/Card"
import FreshnessNote from "../components/FreshnessNote"
import Layout from "../components/Layout"
import { fetchCivics } from "../lib/civicsApi"
import { formatCount } from "../lib/format"
import { useFreshData } from "../lib/useFreshData"

const RECENT = 12

// Render a resolved name, or the raw id when the citizens join missed it.
// Never "Citizen #<id>": some of those ids are election titles, not people
// (eco-app#223). Showing "#456767" keeps the information without asserting
// that a player by that name exists.
function entity(name: string | null, id: string | null): string {
  if (name) return name
  return id ? `#${id}` : "—"
}

export default function Civics() {
  // Refresh contract lives in freshness.ts, not here (eco-app#201).
  const civicsPlane = useFreshData("civics", fetchCivics)
  const report = civicsPlane.data
  const error = civicsPlane.error


  const turnoutPct =
    report && report.turnoutRate !== null ? Math.round(report.turnoutRate * 100) : null

  return (
    <Layout planes={[civicsPlane]}>
      {/* One heading + the live pill as the single intro line (eco-app#97). The
          old tagline's cross-link to Info survives as the dir-card below. */}
      <section className="hero hero-compact">
        <h1 className="hero-title">Civics &amp; governance</h1>
        <Card>
          {report && (report.totalEvents ?? 0) > 0 && (
            <p className="hero-pill" data-testid="civics-pill">
              <span className="pulse-dot" aria-hidden="true" />
              {formatCount(report.totalEvents)} civic events
              {turnoutPct !== null ? ` · ${turnoutPct}% voter turnout` : ""}
            </p>
          )}
          {!report && error && (
            <p className="hero-pill hero-pill-muted" data-testid="civics-error">
              civics report unavailable right now
            </p>
          )}
          <FreshnessNote
            plane="civics"
            loadedAt={civicsPlane.loadedAt}
            refreshing={civicsPlane.refreshing}
            refreshError={civicsPlane.refreshError}
            onRefresh={civicsPlane.refresh}
          />
        </Card>
      </section>

      {report && !report.adminAvailable && (
        <section>
          <Card as="p" className="empty-note" data-testid="civics-unmeasured">
            This site couldn't read the server's civics data, so nothing here was counted. That
            doesn't mean nothing happened. The numbers are unknown, not zero.
          </Card>
        </section>
      )}

      {report && report.adminAvailable && report.totalEvents === 0 && (
        <section>
          <Card as="p" className="empty-note" data-testid="civics-empty">
            No civic events recorded on this server yet. Early in a cycle this is normal.
            Elections, citizenships, and settlements show up here as they happen.
          </Card>
        </section>
      )}

      {report && (report.totalEvents ?? 0) > 0 && (
        <>
          <section className="stats" aria-label="civic snapshot" data-testid="civics-stats">
            <Card className="stat">
              <p className="stat-value">{turnoutPct !== null ? `${turnoutPct}%` : "—"}</p>
              <p className="stat-label">Voter turnout</p>
              <p className="stat-detail">
                {formatCount(report.votesCast)} votes cast · {formatCount(report.abstentions)} chose not to vote
              </p>
            </Card>
            <Card className="stat">
              <p className="stat-value">{formatCount(report.electionsStarted)}</p>
              <p className="stat-label">Elections</p>
              <p className="stat-detail">{formatCount(report.electionsWon)} had a winner</p>
            </Card>
            <Card className="stat">
              {/* Distinct people, not repeated exporter events (eco-app#224). */}
              <p className="stat-value">
                {report.netDistinctCitizens !== null && report.netDistinctCitizens >= 0
                  ? "+"
                  : ""}
                {formatCount(report.netDistinctCitizens)}
              </p>
              <p className="stat-label">Citizens gained or lost</p>
              <p className="stat-detail">
                +{formatCount(report.distinctCitizensGained)} joined / -
                {formatCount(report.distinctCitizensLost)} left ·{" "}
                {formatCount(
                  report.citizensGained === null || report.citizensLost === null
                    ? null
                    : report.citizensGained + report.citizensLost,
                )}{" "}
                citizenship changes logged
              </p>
            </Card>
            <Card className="stat">
              <p className="stat-value">{formatCount(report.residencyMoves)}</p>
              <p className="stat-label">Residency changes</p>
            </Card>
            <Card className="stat">
              <p className="stat-value">{formatCount(report.settlementsFounded)}</p>
              <p className="stat-label">Settlements founded</p>
              <p className="stat-detail">
                {formatCount(report.settlementFoundationsPlaced)} foundations placed ·{" "}
                {formatCount(report.homesteadsStarted)} homesteads started
              </p>
            </Card>
          </section>

          {report.recentElections.length > 0 && (
            <section>
              <h2 className="section-title">
                Recent elections
              </h2>
              <Card>
                <p className="section-sub">
                  Newest {Math.min(RECENT, report.recentElections.length)}
                </p>
                <table tabIndex={0} className="ledger-table" data-testid="elections-table">
                  <thead>
                    <tr>
                      <th>Day</th>
                      <th>Election</th>
                      <th>Proposed by</th>
                    </tr>
                  </thead>
                  <tbody>
                    {report.recentElections.slice(0, RECENT).map((e, i) => (
                      <tr key={`${e.day}-${i}`} data-testid="election-row">
                        <td>{e.day}</td>
                        <td>{entity(e.subject, e.subjectId) || "Election"}</td>
                        <td>{entity(e.proposer, e.proposerId)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Card>
            </section>
          )}

          {report.warnings.length > 0 && (
            <Card as="section">
              <ul className="warn-list" data-testid="civics-warnings">
                {report.warnings.map((w) => (
                  <li key={w}>⚠ {w}</li>
                ))}
              </ul>
            </Card>
          )}
        </>
      )}
    </Layout>
  )
}

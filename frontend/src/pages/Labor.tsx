import { useMemo, useState } from "react"
import { Link } from "react-router-dom"
import Card from "../components/Card"
import Disclosure from "../components/Disclosure"
import FreshnessNote from "../components/FreshnessNote"
import Layout from "../components/Layout"
import { formatCount } from "../lib/format"
import { fetchLaborBoard, type LaborOrder, type LaborPlayer, type SkillNeed, type TownGap } from "../lib/laborApi"
import { useFreshData } from "../lib/useFreshData"

// COI-5310: the job board and what each town lacks. Orders and towns come from the
// jobs mod through /preview/labor-board.json, one source at a time (best effort), so a
// source that did not answer is named as missing, never shown as "no towns".

const GAPS_SHOWN = 5
type SortKey = "labor" | "town" | "recipe"

const SORTS: Record<SortKey, { label: string; order: (a: LaborOrder, b: LaborOrder) => number }> = {
  labor: { label: "Most labor left", order: (a, b) => b.laborLeft - a.laborLeft },
  town: { label: "Nearest town", order: (a, b) => (a.nearestTown ?? "~").localeCompare(b.nearestTown ?? "~") },
  recipe: { label: "Recipe name", order: (a, b) => a.recipe.localeCompare(b.recipe) },
}

// A row is a table in the world, and Eco renumbers those on every load, so the key is
// what the order is, with its place in the list as the tie-break (eco-app labor-board doc).
function orderKey(order: LaborOrder, index: number): string {
  const at = order.location ? `${order.location.x},${order.location.y},${order.location.z}` : "none"
  return `${at}|${order.recipe}|${order.owner ?? ""}|${index}`
}

/** The skills of `needs` this player lacks, as "Mining 2". Empty means they can do the order. */
export function lacking(player: LaborPlayer, needs: SkillNeed[]): SkillNeed[] {
  const held = new Map(player.specialties.map((s) => [s.name, s.level]))
  return needs.filter((need) => (held.get(need.name) ?? 0) < need.level)
}

const skillText = (needs: SkillNeed[]): string => (needs.length ? needs.map((s) => `${s.name} ${s.level}`).join(", ") : "No skill needed")

function Gap({ gap }: { gap: TownGap }) {
  const names = gap.holders.map((h) => `${h.name} (${h.level}${h.town ? `, ${h.town}` : ", no town"})`).join(", ")
  return (
    <li data-testid="labor-gap">
      <strong>{gap.skill}</strong>
      {gap.holderCount === 0 ? (
        <>
          {" "}
          Nobody holds it yet. <Link to="/jobs">See the skills</Link>.
        </>
      ) : (
        <>
          {" "}
          {gap.townlessCount > 0 ? `${gap.townlessCount} with no town. ` : ""}
          Held by {names}
          {gap.holderCount > gap.holders.length ? `, and ${gap.holderCount - gap.holders.length} more` : ""}.
        </>
      )}
    </li>
  )
}

export default function Labor() {
  const plane = useFreshData("labor", (signal) => fetchLaborBoard(signal), [])
  const data = plane.data
  const [who, setWho] = useState("")
  const [sort, setSort] = useState<SortKey>("labor")
  const me = data?.players.find((p) => p.name === who) ?? null
  const orders = useMemo(() => [...(data?.orders ?? [])].sort(SORTS[sort].order), [data, sort])
  const townless = (data?.players ?? []).filter((p) => !p.town)

  return (
    <Layout planes={[plane]} fetchedAtISO={data?.fetchedAtISO}>
      <section className="hero hero-compact">
        <h1 className="hero-title">Labor board</h1>
        <Card>
          <p className="hero-sub">Work waiting to be crafted, and the professions each town still needs.</p>
          <FreshnessNote
            plane="labor"
            loadedAt={plane.loadedAt}
            refreshing={plane.refreshing}
            refreshError={plane.refreshError}
            onRefresh={plane.refresh}
            observedAtISO={data?.fetchedAtISO}
          />
        </Card>
      </section>

      {plane.error && !data && (
        <Card as="p" className="k-empty empty-note" data-testid="labor-error">
          The labor board can't load right now. Try Refresh in a minute.
        </Card>
      )}
      {!data && !plane.error && <Card as="p" className="k-empty empty-note">Loading…</Card>}

      {data && data.warnings.length > 0 && (
        <Card as="p" className="k-empty empty-note" data-testid="labor-warnings">
          Part of the board is missing: {data.warnings.join(" ")}
        </Card>
      )}

      {data && (
        <>
          <h2 className="section-title" id="labor-orders">Work waiting</h2>
          <Card>
            <p className="hero-sub">
              <label>
                Who are you?{" "}
                <select value={who} onChange={(e) => setWho(e.target.value)} data-testid="labor-who">
                  <option value="">Nobody</option>
                  {data.players.map((p) => (
                    <option key={p.name} value={p.name}>{p.name}</option>
                  ))}
                </select>
              </label>{" "}
              <label>
                Sort{" "}
                <select value={sort} onChange={(e) => setSort(e.target.value as SortKey)} data-testid="labor-sort">
                  {Object.entries(SORTS).map(([key, s]) => (
                    <option key={key} value={key}>{s.label}</option>
                  ))}
                </select>
              </label>
            </p>
            {!data.available.orders ? (
              <p data-testid="labor-orders-missing">The work orders did not load, so the board is not showing them.</p>
            ) : orders.length === 0 ? (
              <p data-testid="labor-orders-empty">No work is waiting right now.</p>
            ) : (
              <table tabIndex={0} className="ledger-table" aria-labelledby="labor-orders">
                <thead>
                  <tr>
                    <th>Recipe</th>
                    <th>Table</th>
                    <th>Owner</th>
                    <th>Labor left</th>
                    <th>Skills needed</th>
                    <th>Nearest town</th>
                  </tr>
                </thead>
                <tbody>
                  {orders.map((o, i) => {
                    const short = me ? lacking(me, o.requiredSkills) : []
                    return (
                      <tr key={orderKey(o, i)} data-testid="labor-order">
                        <td>
                          {o.recipe}
                          {/* In the first column so a narrow screen shows it without scrolling. */}
                          {me && <div data-testid="labor-fit"><strong>{short.length === 0 ? "You can do this" : `Needs ${skillText(short)}`}</strong></div>}
                        </td>
                        <td>{o.table}</td>
                        <td>{o.owner ?? "Unclaimed"}</td>
                        <td>{formatCount(o.laborLeft)} of {formatCount(o.laborTotal)}</td>
                        <td>{skillText(o.requiredSkills)}</td>
                        <td>{o.nearestTown ?? "None"}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            )}
          </Card>

          <h2 className="section-title" id="labor-towns">Towns and what they lack</h2>
          {!data.available.towns ? (
            <Card as="p" data-testid="labor-towns-missing">The town list did not load, so the board is not showing it.</Card>
          ) : data.towns.length === 0 ? (
            <Card as="p" data-testid="labor-towns-empty">No town is founded yet.</Card>
          ) : (
            data.towns.map((t) => (
              <Card key={t.name} className={t.active ? undefined : "labor-town-idle"} data-testid="labor-town">
                <h3 className="section-title">{t.name}</h3>
                <p className="hero-sub">
                  {t.citizenCount} {t.citizenCount === 1 ? "citizen" : "citizens"}
                  {t.active ? "" : ", inactive"}
                </p>
                {!data.available.skills ? (
                  <p>The skill list did not load, so what this town lacks is not shown.</p>
                ) : t.missing.length === 0 ? (
                  <p data-testid="labor-town-complete">Every profession has a holder here.</p>
                ) : (
                  <>
                    <ul>{t.missing.slice(0, GAPS_SHOWN).map((g) => <Gap key={g.skill} gap={g} />)}</ul>
                    {t.missing.length > GAPS_SHOWN && (
                      <Disclosure id={`labor-more-${t.name}`} title="More professions" meta={t.missing.length - GAPS_SHOWN} defaultOpen={false}>
                        <ul>{t.missing.slice(GAPS_SHOWN).map((g) => <Gap key={g.skill} gap={g} />)}</ul>
                      </Disclosure>
                    )}
                  </>
                )}
              </Card>
            ))
          )}

          <h2 className="section-title" id="labor-townless">Players with no town</h2>
          <Card>
            {townless.length === 0 ? (
              <p data-testid="labor-townless-empty">Everyone belongs to a town.</p>
            ) : (
              <ul data-testid="labor-townless">
                {townless.map((p) => (
                  <li key={p.name}>
                    <strong>{p.name}</strong> {p.specialties.length ? skillText(p.specialties) : "No specialty yet"}
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </>
      )}
    </Layout>
  )
}

import Card from "../components/Card"
import { useMemo } from "react"
import { Link, useSearchParams } from "react-router-dom"
import ItemLink from "../components/ItemLink"
import FreshnessNote from "../components/FreshnessNote"
import Layout from "../components/Layout"
import UsualPrice from "../components/UsualPrice"
import { fetchItemIndex, type ItemStat } from "../lib/itemsApi"
import { formatCount, prettifyEcoName } from "../lib/format"
import { useFreshData } from "../lib/useFreshData"

const LIST_ROWS = 200

// Sort modes for the directory. "activity" is the index's own ranking (total
// trades + crafted); the others let a shopper re-rank by a single column.
type SortKey = "activity" | "trades" | "volume" | "crafted" | "usual"

const SORTS: Array<{ key: SortKey; label: string }> = [
  { key: "activity", label: "Most activity" },
  { key: "trades", label: "Most trades" },
  { key: "volume", label: "Most money spent" },
  { key: "crafted", label: "Most crafted" },
  { key: "usual", label: "Highest usual price" },
]

function sortItems(items: ItemStat[], key: SortKey): ItemStat[] {
  if (key === "activity") return items // the index is already activity-ranked
  const pick: Record<Exclude<SortKey, "activity">, (r: ItemStat) => number> = {
    trades: (r) => r.tradeCount,
    volume: (r) => r.tradeVolume,
    crafted: (r) => r.craftCount,
    // An item no past cycle sold has no usual price, so it sinks to the bottom.
    usual: (r) => r.norm?.referencePrice ?? -1,
  }
  const f = pick[key]
  return [...items].sort((a, b) => f(b) - f(a))
}

// Directory of every item ever bought, sold, or crafted. Craft-only items are hidden once anything has sold, as noise for a shopper. Before then they are the whole list. Finding one item is the header search box's job, so this page has no box.
export default function Items() {
  const itemsPlane = useFreshData("items", fetchItemIndex)
  const index = itemsPlane.data
  const error = itemsPlane.error
  const [params, setParams] = useSearchParams()
  const q = params.get("q") ?? ""
  const sort = (params.get("sort") ?? "activity") as SortKey

  const update = (patch: Record<string, string>) => {
    const next: Record<string, string> = {}
    if (q) next.q = q
    if (sort !== "activity") next.sort = sort
    for (const [k, v] of Object.entries(patch)) {
      if (v) next[k] = v
      else delete next[k]
    }
    setParams(next, { replace: false })
  }

  const needle = q.trim().toLowerCase()
  const listable = index?.items.filter((r) => !r.item.endsWith("Species")).length ?? 0
  const unsold = !!index && !index.items.some((r) => r.tradeCount > 0)
  const touched = index?.items.filter((r) => !r.pastOnly).length ?? 0
  const visible = useMemo(() => {
    if (!index) return []
    // Plants and trees sit in the harvest log as "species". None has an item page.
    const things = index.items.filter((r) => !r.item.endsWith("Species"))
    // Past-cycle rows stay: their usual price is the list a new cycle prices from (COI-5360).
    let rows = things.some((r) => r.tradeCount > 0) ? things.filter((r) => r.tradeCount > 0 || r.pastOnly) : things
    if (needle) rows = rows.filter((r) => prettifyEcoName(r.item).toLowerCase().includes(needle))
    return sortItems(rows, sort).slice(0, LIST_ROWS)
  }, [index, needle, sort])

  return (
    <Layout fetchedAtISO={index?.fetchedAtISO} planes={[itemsPlane]}>
      <section className="hero hero-compact">
        <h1 className="hero-title">
          Every <span className="accent">item</span> the world has touched
        </h1>
        <Card>
          <p className="hero-kicker">Item directory, with what each item usually sells for</p>
          {!index && error && (
            <p className="hero-pill hero-pill-muted" data-testid="items-error">
              item directory unavailable right now
            </p>
          )}
          <FreshnessNote plane="items" loadedAt={itemsPlane.loadedAt} />
        </Card>
      </section>

      {index && touched === 0 && (
        <section>
          <Card as="p" className="empty-note" data-testid="items-empty">
            No items recorded on this server yet. Early in a cycle this is normal, so check back
            after a few days of trading and crafting.
          </Card>
        </section>
      )}

      {index && index.totalItems > 0 && (
        <>
          {q && (
            <Card as="section" className="filter-row">
              <button className="button" onClick={() => update({ q: "" })}>
                Clear the “{q}” filter
              </button>
            </Card>
          )}

          {unsold && (
            <section>
              <Card as="p" className="empty-note" data-testid="items-unsold">
                Nothing has sold yet this cycle, so this lists what has been made. The search box
                above finds any item, made or not.
              </Card>
            </section>
          )}

          <Card as="section" className="controls-row" data-testid="items-controls">
            <div className="sort-buttons" role="group" aria-label="Sort items">
              <span className="sort-label">Sort by:</span>
              {SORTS.map((s) => (
                <button
                  key={s.key}
                  className={`chip ${sort === s.key ? "chip-active" : ""}`}
                  onClick={() => update({ sort: s.key === "activity" ? "" : s.key })}
                  data-testid={`sort-${s.key}`}
                  aria-pressed={sort === s.key}
                >
                  {s.label}
                </button>
              ))}
            </div>
          </Card>

          <section>
            <h2 className="section-title">
              Items {q ? `matching "${q}"` : ""}
            </h2>
            <Card>
              <p className="section-sub">
                Usual price is what the item went for in a typical past cycle, in credits. An item no past cycle sold has none yet. Items nobody has traded this cycle are listed with 0 trades, so sort by usual price to see every item's.
              </p>
              <p className="section-sub">
                Showing {visible.length}
                {listable > visible.length ? ` of ${formatCount(listable)}` : ""}
              </p>
              {visible.length === 0 ? (
                <Card as="p" className="empty-note" data-testid="items-no-match">
                  No items match.
                </Card>
              ) : (
                <table tabIndex={0} className="ledger-table" data-testid="items-table">
                  <thead>
                    <tr>
                      <th>Item</th>
                      <th className="num">Usual price</th>
                      <th className="num">Trades</th>
                      <th className="num">Money spent</th>
                      <th className="num">Crafted</th>
                    </tr>
                  </thead>
                  <tbody>
                    {visible.map((r) => (
                      <tr key={r.item} data-testid="item-row">
                        <td>
                          <ItemLink className="linklike" item={r.item}>
                            {prettifyEcoName(r.item)}
                          </ItemLink>
                        </td>
                        <td className="num" data-testid="item-usual-price">
                          <UsualPrice norm={r.norm} compact />
                        </td>
                        <td className="num">{formatCount(r.tradeCount)}</td>
                        <td className="num">
                          {r.tradeVolume ? formatCount(r.tradeVolume) : "—"}
                        </td>
                        <td className="num">{r.craftCount ? formatCount(r.craftCount) : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </Card>
          </section>

          {index.warnings.length > 0 && (
            <Card as="section">
              <ul className="warn-list" data-testid="items-warnings">
                {index.warnings.map((w) => (
                  <li key={w}>⚠ {w}</li>
                ))}
              </ul>
            </Card>
          )}

          <section className="k-card-grid k-card-grid--condensed dir-cards">
            <Card as={Link} className="k-card dir-card" to="/trade" data-testid="link-trade">
              <h2>Trade →</h2>
              <p>The market, and every single trade with its price over time.</p>
            </Card>
            <Card as={Link} className="k-card dir-card" to="/crafting" data-testid="link-crafting">
              <h2>Crafting atlas →</h2>
              <p>What the world is making: the top items and stations.</p>
            </Card>
          </section>
        </>
      )}
    </Layout>
  )
}

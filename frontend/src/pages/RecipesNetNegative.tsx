import Card from "../components/Card"
import { useState } from "react"
import { Link, useSearchParams } from "react-router-dom"
import FreshnessNote from "../components/FreshnessNote"
import ItemLink from "../components/ItemLink"
import Layout from "../components/Layout"
import { ROI_BASIS, RoiNet } from "../components/RecipeRoi"
import { formatCount, formatMoney } from "../lib/format"
import { itemPageHref, recipeAnchor } from "../lib/itemPage"
import { fetchRecipeRoi, roiPath, signedMoney, type RecipeRoi } from "../lib/recipeRoiApi"
import { useFreshData } from "../lib/useFreshData"

// Every recipe that loses money at typical market prices, grouped by the mod it
// came from. The same rows are JSON at /preview/recipe-roi.json?verdict=negative.

type SortKey = "loss" | "pct" | "name"

const SORTS: Record<SortKey, { label: string; cmp: (a: RecipeRoi, b: RecipeRoi) => number }> = {
  loss: { label: "biggest loss", cmp: (a, b) => (a.net ?? 0) - (b.net ?? 0) },
  pct: { label: "worst return %", cmp: (a, b) => (a.roiPct ?? 0) - (b.roiPct ?? 0) },
  name: { label: "name", cmp: (a, b) => a.displayName.localeCompare(b.displayName) },
}

function href(r: RecipeRoi): string {
  return `${itemPageHref(r.product)}#${recipeAnchor(r.recipe)}`
}

export default function RecipesNetNegative() {
  const [params, setParams] = useSearchParams()
  const sort = (params.get("sort") as SortKey) in SORTS ? (params.get("sort") as SortKey) : "loss"
  const caloriePrice = Number(params.get("caloriePrice")) || 0
  const minutePrice = Number(params.get("minutePrice")) || 0
  const [cal, setCal] = useState(caloriePrice ? String(caloriePrice * 1000) : "")
  const [min, setMin] = useState(minutePrice ? String(minutePrice) : "")

  const plane = useFreshData(
    "recipes",
    (signal) => fetchRecipeRoi({ verdict: "negative", caloriePrice, minutePrice }, signal),
    [caloriePrice, minutePrice],
  )
  const data = plane.data
  const groups = new Map<string, RecipeRoi[]>()
  for (const r of data?.recipes ?? []) groups.set(r.mod, [...(groups.get(r.mod) ?? []), r])
  const mods = (data?.byMod ?? []).filter((m) => groups.has(m.mod)).sort((a, b) => a.totalLoss - b.totalLoss)

  const set = (patch: Record<string, string>) => {
    const next = new URLSearchParams(params)
    for (const [k, v] of Object.entries(patch)) {
      if (v) next.set(k, v)
      else next.delete(k)
    }
    setParams(next, { replace: true })
  }

  return (
    <Layout planes={[plane]}>
      <section className="hero hero-compact">
        <h1 className="hero-title">Recipes that lose money</h1>
        <Card>
          <p className="hero-kicker">
            <Link to="/recipes" className="linklike">
              ← Recipe directory
            </Link>
          </p>
          <p className="hero-sub">
            Every recipe that loses money across the whole range of usual prices, {ROI_BASIS}, grouped by the mod it
            comes from. The range runs from the worst case to the best case of each item's usual trade spread. A recipe
            whose range includes zero is neutral and is not listed here.
          </p>
          <FreshnessNote plane="recipes" loadedAt={plane.loadedAt} />
        </Card>
      </section>

      {plane.error && !data && (
        <Card as="p" className="k-empty empty-note" data-testid="roi-error">
          The recipe returns can't load right now. Try again in a minute.
        </Card>
      )}
      {!data && !plane.error && <Card as="p" className="k-empty empty-note">Pricing every recipe…</Card>}

      {data && (
        <section aria-labelledby="roi-coverage" data-testid="roi-coverage">
          <h2 className="section-title" id="roi-coverage">
            Coverage
          </h2>
          <Card>
            <p>
              Of {formatCount(data.coverage.total)} recipes, {formatCount(data.coverage.positive)} are net positive,{" "}
              {formatCount(data.coverage.neutral)} are neutral because their range of outcomes includes zero,{" "}
              <strong>{formatCount(data.coverage.negative)} clearly lose money</strong>, {formatCount(data.coverage.unknown)} are unknown because a line has no past trades to price it, and{" "}
              {formatCount(data.coverage.skill)} make skill books or scrolls, which are worth their unlock rather than a
              market price and are left out. {formatCount(data.coverage.research ?? 0)} make research papers, which are
              consumed at a Research Table to make upgrade modules and skill books and rarely sold, so they keep their
              numbers but take no market verdict.
            </p>
            {data.calorieRate && (
            <p className="section-sub" data-testid="roi-calorie-rate">
              Labor calories are priced at {formatMoney(data.calorieRate.per1000Calories)} per 1,000 calories (
              {data.calorieRate.method}) and counted with the inputs. Set your own rate below.
            </p>
            )}
            {!data.modAttribution.available && (
              <p className="section-sub">Mod attribution is off here: {data.modAttribution.note}.</p>
            )}
            <form
              className="filter-row"
              onSubmit={(e) => {
                e.preventDefault()
                set({ caloriePrice: cal ? String(Number(cal) / 1000) : "", minutePrice: min })
              }}
            >
              <label>
                Price per 1,000 calories{" "}
                <input
                  className="k-input filter-input"
                  inputMode="decimal"
                  value={cal}
                  onChange={(e) => setCal(e.target.value)}
                  size={6}
                  data-testid="roi-calorie-price"
                />
              </label>{" "}
              <label>
                Price per craft minute{" "}
                <input
                  className="k-input filter-input"
                  inputMode="decimal"
                  value={min}
                  onChange={(e) => setMin(e.target.value)}
                  size={6}
                  data-testid="roi-minute-price"
                />
              </label>{" "}
              <button className="k-btn" type="submit">
                Reprice
              </button>
            </form>
            <p className="section-sub">
              Sort by{" "}
              {(Object.keys(SORTS) as SortKey[]).map((k, i) => (
                <span key={k}>
                  {i > 0 && ", "}
                  {k === sort ? (
                    <strong>{SORTS[k].label}</strong>
                  ) : (
                    <button type="button" className="linklike" onClick={() => set({ sort: k === "loss" ? "" : k })}>
                      {SORTS[k].label}
                    </button>
                  )}
                </span>
              ))}
              . The same list as JSON:{" "}
              <a className="linklike" href={roiPath({ verdict: "negative", caloriePrice, minutePrice })}>
                {roiPath({ verdict: "negative" })}
              </a>
            </p>
          </Card>
        </section>
      )}

      {mods.map((m) => {
        const rows = [...(groups.get(m.mod) ?? [])].sort(SORTS[sort].cmp)
        return (
          <section key={m.mod} aria-labelledby={`mod-${m.mod}`} data-testid="roi-mod-group">
            <h2 className="section-title" id={`mod-${m.mod}`}>
              {m.mod}
            </h2>
            <Card>
              <p className="section-sub">
                {formatCount(m.negative)} of {formatCount(m.recipes)} recipes lose money, {formatCount(m.unknown)}{" "}
                unknown, total {signedMoney(m.totalLoss, formatMoney)}
              </p>
              <table tabIndex={0} className="ledger-table" data-testid="roi-negative-table">
                <thead>
                  <tr>
                    <th>Recipe</th>
                    <th>Makes</th>
                    <th className="num">Sells for</th>
                    <th className="num">Inputs cost</th>
                    <th className="num">Net per craft (range)</th>
                    {data?.recipes.some((r) => r.netOfLabor != null) && <th className="num">Net of labor</th>}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.recipe} data-testid="roi-negative-row">
                      <td>
                        <Link className="linklike" to={href(r)}>
                          {r.displayName}
                        </Link>
                      </td>
                      <td>
                        <ItemLink className="linklike" item={r.product}>
                          {r.productName}
                        </ItemLink>
                      </td>
                      <td className="num">{formatMoney(r.outputValue ?? 0)}</td>
                      <td className="num">{formatMoney(r.inputCost ?? 0)}</td>
                      <td className="num">
                        <RoiNet roi={r} />
                      </td>
                      {r.netOfLabor != null && <td className="num">{signedMoney(r.netOfLabor, formatMoney)}</td>}
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          </section>
        )
      })}
    </Layout>
  )
}

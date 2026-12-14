import Card from "../components/Card"
import { useMemo } from "react"
import { Link, Navigate, useSearchParams } from "react-router-dom"
import { useItemParam } from "../lib/useItemParam"
import { tagHref } from "../lib/itemSearch"
import ItemLink from "../components/ItemLink"
import FreshnessNote from "../components/FreshnessNote"
import Layout from "../components/Layout"
import { recipeHref } from "../lib/itemPage"
import { searchRecipes } from "../lib/recipeSearch"
import { fetchRecipeIndex, type Recipe } from "../lib/recipesApi"
import { formatCount, formatDuration, prettifyEcoName } from "../lib/format"
import { useFreshData } from "../lib/useFreshData"

const LIST_ROWS = 200

// The recipe browse surface (eco-app#101), modeled on pages/Items.tsx: every
// control is URL-driven and deep-linkable, rows deep-link to the per-recipe
// card on its item page (recipeHref, eco-app#8383). The whole recipe graph is one static bundled
// payload (recipes.py / eco-app#100), so filtering is entirely client-side.
//
// Filters: ?q= (recipe, product and ingredient names, ranked by lib/recipeSearch), ?skill= (the
// profession gate), ?station=, and ?ingredient= — the reverse lookup, "what can
// I make with X", the highest-value filter, reached by clicking an ingredient
// on the detail page.

// Craft time reads better as a coarse duration than a raw "0.64 min".
function craftTime(minutes: number): string {
  if (!minutes) return "—"
  return formatDuration(minutes * 60)
}

// A one-line ingredient summary for the list row: the first few pretty names,
// with a "+N more" tail so a long BOM stays on one line.
function ingredientSummary(r: Recipe) {
  if (r.ingredients.length === 0) return "—"
  const shown = r.ingredients.slice(0, 3)
  return (
    <>
      {shown.map((ingredient, i) => (
        <span key={`${ingredient.item}-${i}`}>
          {ingredient.isTag ? (
            <Link className="linklike" to={tagHref(ingredient.item)}>
              {ingredient.displayName}
            </Link>
          ) : (
            <ItemLink className="linklike" item={ingredient.item}>
              {ingredient.displayName}
            </ItemLink>
          )}
          {i < shown.length - 1 ? ", " : ""}
        </span>
      ))}
      {r.ingredients.length > shown.length ? ` +${r.ingredients.length - shown.length} more` : ""}
    </>
  )
}

export default function Recipes() {
  // Refresh contract lives in freshness.ts, not here (eco-app#201).
  const recipesPlane = useFreshData("recipes", fetchRecipeIndex)
  const index = recipesPlane.data
  const error = recipesPlane.error
  const [params, setParams] = useSearchParams()
  const q = params.get("q") ?? ""
  const skill = params.get("skill") ?? ""
  const station = params.get("station") ?? ""
  const ingredient = params.get("ingredient") ?? ""
  const spelled = useItemParam("ingredient")

  // Preserve the other params when one control changes.
  const update = (patch: Record<string, string>) => {
    const next: Record<string, string> = {}
    if (q) next.q = q
    if (skill) next.skill = skill
    if (station) next.station = station
    if (ingredient) next.ingredient = ingredient
    for (const [k, v] of Object.entries(patch)) {
      if (v) next[k] = v
      else delete next[k]
    }
    setParams(next, { replace: false })
  }

  // Station facet options, prettified and sorted by display name.
  const stationOptions = useMemo(() => {
    if (!index) return []
    return Object.keys(index.byStation)
      .map((id) => ({ id, label: prettifyEcoName(id) }))
      .sort((a, b) => a.label.localeCompare(b.label))
  }, [index])

  const typed = q.trim()
  const found = useMemo(() => {
    if (!index) return { makes: [], uses: [] }
    let rows = index.recipes
    if (skill) rows = rows.filter((r) => r.skill?.name === skill)
    if (station) rows = rows.filter((r) => r.station === station)
    // An item is also an ingredient wherever a recipe takes one of its tags.
    if (ingredient)
      rows = rows.filter((r) =>
        r.ingredients.some((i) => i.item === ingredient || (i.isTag && index?.tags[i.item]?.includes(ingredient))),
      )
    // Ranked before the cap, so the cap never drops the recipe that makes it.
    const { makes, uses } = searchRecipes(rows, typed)
    const shown = makes.slice(0, LIST_ROWS)
    return { makes: shown, uses: uses.slice(0, LIST_ROWS - shown.length) }
  }, [index, skill, station, ingredient, typed])
  const visible = found.makes.length + found.uses.length

  const row = (r: Recipe) => (
    <tr key={r.name} data-testid="recipe-row">
      <td>
        <Link className="linklike" to={recipeHref(r)}>
          {r.displayName}
        </Link>
        {/* Says why "Smelt Iron" answers "iron bar". */}
        {typed && r.product.displayName !== r.displayName && (
          <span className="recipe-makes">makes {r.product.displayName}</span>
        )}
      </td>
      <td>{r.station ? prettifyEcoName(r.station) : "—"}</td>
      <td>
        {r.skill
          ? `${prettifyEcoName(r.skill.name.replace(/Skill$/, ""))} ${r.skill.level > 0 ? `level ${r.skill.level}` : ""}`.trim()
          : "—"}
      </td>
      <td>{ingredientSummary(r)}</td>
      <td className="num">{r.laborCost ? formatCount(r.laborCost) : "—"}</td>
      <td className="num">{craftTime(r.craftMinutes)}</td>
    </tr>
  )

  const total = index?.recipes.length ?? 0
  const anyFilter = Boolean(q || skill || station || ingredient)

  if (spelled.redirect) return <Navigate to={spelled.redirect} replace />

  return (
    <Layout fetchedAtISO={index?.fetchedAtISO} planes={[recipesPlane]}>
      <section className="hero hero-compact">
        <h1 className="hero-title">
          Every way to <span className="accent">craft</span> in Eco
        </h1>
        <Card>
          <p className="hero-kicker">Recipe directory</p>
          {!index && error && (
            <p className="hero-pill hero-pill-muted" data-testid="recipes-error">
              recipe directory unavailable right now
            </p>
          )}
          <FreshnessNote plane="recipes" loadedAt={recipesPlane.loadedAt} />
        </Card>
      </section>

      {index && total === 0 && (
        <Card as="section">
          <Card as="p" className="empty-note" data-testid="recipes-empty">
            No recipes to show. The recipe list is built into the site, so if this keeps happening,
            the site was built without it.
          </Card>
          {index.warnings.length > 0 && (
            <ul className="warn-list" data-testid="recipes-warnings">
              {index.warnings.map((w) => (
                <li key={w}>⚠ {w}</li>
              ))}
            </ul>
          )}
        </Card>
      )}

      {index && total > 0 && (
        <>
          <Card as="section" className="filter-row">
            <input
              className="filter-input"
              type="search"
              placeholder="Filter by product or ingredient name…"
              value={q}
              onChange={(e) => update({ q: e.target.value })}
              data-testid="recipes-filter"
            />
            <select
              className="filter-select"
              value={skill}
              onChange={(e) => update({ skill: e.target.value })}
              data-testid="recipes-skill-filter"
              aria-label="Filter by profession"
            >
              <option value="">Any profession</option>
              {index.skills.map((s) => (
                <option key={s.name} value={s.name}>
                  {s.displayName}
                </option>
              ))}
            </select>
            <select
              className="filter-select"
              value={station}
              onChange={(e) => update({ station: e.target.value })}
              data-testid="recipes-station-filter"
              aria-label="Filter by station"
            >
              <option value="">Any station</option>
              {stationOptions.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.label}
                </option>
              ))}
            </select>
            {anyFilter && (
              <button
                className="button"
                onClick={() => setParams({}, { replace: false })}
                data-testid="recipes-clear"
              >
                Clear
              </button>
            )}
          </Card>

          {ingredient && (
            <Card as="section" className="controls-row" data-testid="recipes-ingredient-pill">
              <button
                className="chip chip-active"
                aria-label={`Clear ingredient filter: ${spelled.name ?? prettifyEcoName(ingredient)}`}
                onClick={() => update({ ingredient: "" })}
              >
                Made with {spelled.name ?? prettifyEcoName(ingredient)} ✕
              </button>
            </Card>
          )}

          <section>
            <h2 className="section-title">
              Recipes
            </h2>
            <Card>
              <p className="section-sub">
                Showing {visible}
                {total > visible ? ` of ${formatCount(total)}` : ""}
              </p>
              {visible === 0 ? (
                <Card as="p" className="empty-note" data-testid="recipes-no-match">
                  No recipes match these filters.
                </Card>
              ) : (
                <table tabIndex={0} className="ledger-table" data-testid="recipes-table">
                  <thead>
                    <tr>
                      <th>Recipe</th>
                      <th>Station</th>
                      <th>Profession</th>
                      <th>Ingredients</th>
                      <th className="num">Labor</th>
                      <th className="num">Time</th>
                    </tr>
                  </thead>
                  {found.makes.length > 0 && <tbody data-testid="recipes-makes">{found.makes.map(row)}</tbody>}
                  {found.uses.length > 0 && (
                    <tbody data-testid="recipes-uses">
                      {typed && (
                        <tr className="recipe-group">
                          <th scope="rowgroup" colSpan={6}>
                            {found.makes.length > 0
                              ? `These use “${typed}” as an ingredient`
                              : `No recipe makes “${typed}”. These use it.`}
                          </th>
                        </tr>
                      )}
                      {found.uses.map(row)}
                    </tbody>
                  )}
                </table>
              )}
            </Card>
          </section>

          {index.warnings.length > 0 && (
            <Card as="section">
              <ul className="warn-list" data-testid="recipes-warnings">
                {index.warnings.map((w) => (
                  <li key={w}>⚠ {w}</li>
                ))}
              </ul>
            </Card>
          )}

          <section className="k-card-grid k-card-grid--condensed dir-cards">
            <Card as={Link} className="k-card dir-card" to="/items" data-testid="link-items">
              <h2>Item directory →</h2>
              <p>Every item's market history: trades, prices, who makes it, and who sells it.</p>
            </Card>
            <Card as={Link} className="k-card dir-card" to="/crafting" data-testid="link-crafting">
              <h2>Crafting atlas →</h2>
              <p>What the world is actually making: the top items and stations.</p>
            </Card>
          </section>
        </>
      )}
    </Layout>
  )
}

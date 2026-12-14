import Card from "../components/Card"
import { useEffect, useState } from "react"
import { Link, Navigate, useLocation, useSearchParams } from "react-router-dom"
import CopyFactLink from "../components/CopyFactLink"
import EcoRichText from "../components/EcoRichText"
import FreshnessNote from "../components/FreshnessNote"
import ItemAnswers from "../components/ItemAnswers"
import ItemPrice from "../components/ItemPrice"
import Layout from "../components/Layout"
import RecipeCard from "../components/RecipeCard"
import { RoiCompare } from "../components/RecipeRoi"
import { holdInView } from "../lib/holdInView"
import { itemPageId, itemPageModel, pivotItemFor, recipeHref, sortMakes } from "../lib/itemPage"
import { fetchItemPivot, type ItemFeedRow, type ItemPivot } from "../lib/itemsApi"
import { loadCatalog } from "../lib/itemLookup"
import { canonicalItemPageId, tagHref, tagsOfItem, type CatalogTag } from "../lib/itemSearch"
import { fetchRecipeIndex, fetchRecipesForProduct, type Recipe } from "../lib/recipesApi"
import { fetchRecipeRoi, type RecipeRoi } from "../lib/recipeRoiApi"
import { formatCount, formatDuration, formatMoney, formatRelative, prettifyEcoName } from "../lib/format"
import { isTypicalCycle, POOLED_CURRENCY, typicalSpan, type PriceNorm } from "../lib/priceNorm"
import { suggestPrice } from "../lib/priceSuggestion"
import { useFreshData } from "../lib/useFreshData"

// Maps the raw production action id to a past-tense verb for the feed lines.
const ACTION_VERBS: Record<string, string> = {
  ItemCraftedAction: "crafted",
  HarvestOrHunt: "harvested",
  ChopTree: "felled",
  DigOrMine: "mined",
}

const PAGE_SIZE = 50
// "What it's used in" can run to hundreds for a tag member like a log. The
// recipe directory already filters by ingredient, so the rest go there.
const USED_IN_SHOWN = 30

type EventType = "all" | "craft" | "trade"

// A run of collapsed identical events reads as "(×N over 3 minutes)". A single
// event carries no run tail.
function runTail(row: ItemFeedRow): string {
  if (row.runCount <= 1) return ""
  const noun = row.kind === "craft" ? "crafts" : "trades"
  return ` (${formatCount(row.runCount)} ${noun} over ${formatDuration(row.spanSeconds)})`
}

// One feed row rendered as a single relative-time sentence. Compressed runs sum
// their quantity, so "crafted 100 Hewn Log" is the whole run, not one event.
// Feed rows and offers share the pivot's one item-level norm (eco-app#8368).
function FeedLine({ row, item, now, norm }: { row: ItemFeedRow; item: string; now: number; norm?: PriceNorm | null }) {
  const when = formatRelative(row.time, now)
  if (row.kind === "craft") {
    const verb = ACTION_VERBS[row.actionType] ?? "made"
    const at =
      row.station && row.station !== "(hand)" ? ` at ${prettifyEcoName(row.station)}` : ""
    return (
      <li data-testid="item-feed-row">
        <span className="pivot-day">{when}</span>{" "}
        <strong><EcoRichText text={row.actor || "someone"} /></strong> {verb} {formatCount(row.quantity)} {item}
        {at}
        {runTail(row)}
      </li>
    )
  }
  return (
    <li data-testid="item-feed-row">
      <span className="pivot-day">{when}</span>{" "}
      <strong><EcoRichText text={row.seller || "someone"} /></strong> sold {formatCount(row.quantity)} {item} to{" "}
      <strong><EcoRichText text={row.buyer || "someone"} /></strong>
      {row.unitPrice !== null && row.currency ? (
        <>
          {" "}
          <ItemPrice
            price={row.unitPrice}
            norm={row.norm ?? norm}
            currency={row.currency}
            showCurrency
            prefix="@ "
            layout="inline"
          />
        </>
      ) : null}
      {runTail(row)}
    </li>
  )
}

// `via` holds this item's tags: a recipe that takes it through one says so.
function RecipeLinks({ recipes, testId, via }: { recipes: Recipe[]; testId: string; via?: CatalogTag[] }) {
  return (
    <ul className="recipe-list" data-testid={testId}>
      {recipes.map((r) => (
        <li key={r.name}>
          <Link className="linklike" to={recipeHref(r)}>
            {r.displayName}
          </Link>{" "}
          <span className="section-sub">{r.station ? `at ${prettifyEcoName(r.station)}` : "by hand"}</span>
          {r.ingredients
            .filter((c) => c.isTag && via?.some((t) => t.tag === c.item))
            .map((c) => (
              <span key={c.item} className="section-sub">
                {" "}
                · takes any{" "}
                <Link className="linklike" to={tagHref(c.item)}>
                  {c.displayName}
                </Link>
              </span>
            ))}
        </li>
      ))}
    </ul>
  )
}

// One page per item (eco-app#8383), keyed ?id=<item id minus "Item">: the market
// (an actionable summary over a reverse-chrono feed of crafts and trades), every
// recipe that makes it as a card, and, one tap away, what it goes into. Search / actor / type
// filters and the page are deep-linkable (?q= ?actor= ?type= ?page=), and
// /recipe?id= lands on its card here by anchor.
// The day-0 suggestion: what the item went for in past cycles, labelled by what it is
// relative to, since this cycle's own sales are not there yet (COI-4517).
function ReferencePrice({ norm, item, sales: thisCycle }: { norm: PriceNorm; item: string; sales: number }) {
  const price = norm.referencePrice as number
  const typical = isTypicalCycle(norm)
  const span = typical ? typicalSpan(norm) : null
  const stage = norm.basis === "stage" && norm.stage ? ` at ${norm.stage}` : ""
  const unit = typical ? "credits" : (norm.referenceCurrency ?? "credits")
  const sales = `${formatCount(norm.n)} sale${norm.n === 1 ? "" : "s"}${norm.cycles ? ` over ${formatCount(norm.cycles)} cycles` : ""}`
  return (
    <>
      <ul className="rank-rows" data-testid="item-reference-list">
        <li>
          <div className="rank-row">
            <span className="rank-name">{typical ? "Typical past price" : "Usual price"}</span>
            <span className="rank-count" data-testid="item-reference-price">
              {formatMoney(price)} {unit} per unit
            </span>
          </div>
        </li>
        {span && (
          <li>
            <div className="rank-row">
              <span className="rank-name">Range across past cycles</span>
              <span className="rank-count" data-testid="item-reference-range">
                {formatMoney(span[0])} to {formatMoney(span[1])} credits
              </span>
            </div>
          </li>
        )}
      </ul>
      <Card as="p" className="empty-note" data-testid="item-reference-basis">
        {typical
          ? `${thisCycle === 0 ? "Nothing has sold this cycle yet" : `Only ${formatCount(thisCycle)} sale${thisCycle === 1 ? "" : "s"} this cycle so far`}, so this is what ${item} went for${stage} in a typical past cycle, from ${sales}. Each cycle's credits run higher or lower than a typical one, so it is relative to past cycles' credits, not today's. Start near it and move toward what other stores ask.`
          : `${thisCycle === 0 ? `No sale of ${item} this cycle yet` : `Only ${formatCount(thisCycle)} sale${thisCycle === 1 ? "" : "s"} of ${item} this cycle so far`}, so this is its usual price${stage} in ${unit}, the currency most of this cycle trades in, from ${sales}.`}
      </Card>
    </>
  )
}

export default function Item() {
  const [params, setParams] = useSearchParams()
  const location = useLocation()
  const id = params.get("id") ?? ""
  const legacyItem = params.get("item") ?? ""
  const q = params.get("q") ?? ""
  const actor = params.get("actor") ?? ""
  const type = (params.get("type") ?? "all") as EventType
  const page = Math.max(1, Number.parseInt(params.get("page") ?? "1", 10) || 1)

  // This item's recipes come first and alone: the whole graph is 1.2 MB, too
  // heavy for the most-linked page, so it loads only when asked for (uses and
  // byproducts need it). The recipes also name the id the market is keyed by,
  // so the pivot waits for them, or for their failure and then guesses.
  const makesPlane = useFreshData(
    "recipes",
    (signal) => (id ? fetchRecipesForProduct(id, signal) : Promise.resolve(null)),
    [id],
  )
  const makesIndex = makesPlane.data
  const makes = makesIndex ? sortMakes(makesIndex.recipes, id) : []
  const item = !id ? "" : makesIndex ? pivotItemFor(makes, id) : makesPlane.error ? pivotItemFor([], id) : ""

  // Each recipe's ROI at typical market prices (COI-4773). Keyed by the product
  // the recipes resolved to, so it waits for them. A failure only hides the block.
  const roiProduct = makes[0]?.product.item ?? ""
  const caloriePrice = Number(params.get("caloriePrice")) || 0
  const minutePrice = Number(params.get("minutePrice")) || 0
  const roiPlane = useFreshData(
    "recipes",
    (signal) =>
      roiProduct
        ? fetchRecipeRoi({ product: roiProduct, caloriePrice, minutePrice }, signal)
        : Promise.resolve(null),
    [roiProduct, caloriePrice, minutePrice],
  )
  const roiBy = new Map<string, RecipeRoi>((roiPlane.data?.recipes ?? []).map((r) => [r.recipe, r]))
  const roiRows = makes.map((r) => roiBy.get(r.name)).filter((r): r is RecipeRoi => !!r)

  // Tags and the id's real spelling come from the catalog. It loads beside the
  // page, which never waits for it (COI-4532).
  const catalogPlane = useFreshData("recipes", () => (id ? loadCatalog() : Promise.resolve(null)), [!!id])
  const catalog = catalogPlane.data
  const spelled = catalog && id ? canonicalItemPageId(catalog, id) : null
  const tags = catalog && id ? tagsOfItem(catalog, id) : []
  // Until then a miss may only be the wrong capitals, so claim nothing is absent.
  const idSettled = !!catalog || !!catalogPlane.error

  const [wantGraph, setWantGraph] = useState(false)
  const graphPlane = useFreshData(
    "recipes",
    (signal) => (wantGraph ? fetchRecipeIndex(signal) : Promise.resolve(null)),
    [wantGraph],
  )
  const model = graphPlane.data && id ? itemPageModel(graphPlane.data, id) : null

  // Refresh contract lives in freshness.ts, not here (eco-app#201). `item` is
  // in the deps, so a pivot always belongs to the item currently in the URL —
  // and so does an error.
  const itemPlane = useFreshData(
    "items",
    (signal) => (item ? fetchItemPivot(item, signal) : Promise.resolve(null)),
    [item],
  )
  const fetched: ItemPivot | null = itemPlane.data
  const erroredItem = itemPlane.error ? item : null

  // Gate on the item the state belongs to, so switching items shows a clean
  // loading gap rather than the previous item's data.
  const pivot = fetched && fetched.item === item ? fetched : null
  const error = erroredItem === item
  const pretty = makes[0]?.product.displayName ?? model?.displayName ?? (id ? prettifyEcoName(id) : "")

  // A /recipe?id= redirect arrives with #recipe-<name>. The card renders only
  // once the graph loads, so move focus to it then and hold it on screen.
  const hash = location.hash
  useEffect(() => {
    if (!hash || !makesIndex) return
    const card = document.getElementById(decodeURIComponent(hash.slice(1)))
    if (!card) return
    card.focus({ preventScroll: true })
    return holdInView(card, "start")
  }, [hash, makesIndex])

  // Preserve the other params when one control changes; always reset to page 1
  // (except when the page itself changes).
  const update = (patch: Record<string, string>) => {
    const next: Record<string, string> = { id }
    if (q) next.q = q
    if (actor) next.actor = actor
    if (type !== "all") next.type = type
    if (page > 1) next.page = String(page)
    for (const [k, v] of Object.entries(patch)) {
      if (v) next[k] = v
      else delete next[k]
    }
    if (!("page" in patch)) delete next.page
    setParams(next, { replace: false })
  }

  const summary = pivot?.summary
  const suggestion = pivot ? suggestPrice(pivot.trades) : null
  // Too few sales this cycle to trust: past cycles' reference stands in, or sits
  // beside a suggestion one sale could set (COI-4517).
  const thinSales = suggestion ? suggestion.sales : 0
  const reference = pivot && thinSales < 5 && pivot.norm?.referencePrice != null ? pivot.norm : null
  const hasPriceSection = !!pivot && (pivot.tradeCount > 0 || !!reference)
  // A shelf offer is a price even before anything has sold or been made (COI-4518).
  const hasShelfSections =
    !!pivot &&
    !!summary &&
    (pivot.tradeCount > 0 || pivot.craftCount > 0 || summary.supply.offers.length > 0 || summary.demand.offers.length > 0)
  // Reference "now" for relative time: the world clock if we have it, else the
  // newest event on the page (formatRelative clamps future to "just now").
  // Plain consts — react-compiler memoizes; a manual useMemo here trips its
  // preserve-manual-memoization rule.
  const now = !pivot
    ? 0
    : pivot.worldClockS !== null
      ? pivot.worldClockS
      : pivot.feed.reduce((mx, r) => Math.max(mx, r.time), 0)

  // Distinct actors (crafters + both trade sides) for the actor dropdown.
  const actorSet = new Set<string>()
  for (const r of pivot?.feed ?? []) {
    for (const name of [r.actor, r.seller, r.buyer]) {
      if (name) actorSet.add(name)
    }
  }
  const actors = [...actorSet].sort((a, b) => a.localeCompare(b))

  const needle = q.trim().toLowerCase()
  const filtered = (pivot?.feed ?? []).filter((r) => {
    if (type !== "all" && r.kind !== type) return false
    if (actor && r.actor !== actor && r.seller !== actor && r.buyer !== actor) return false
    if (needle) {
      const hay = [r.actor, r.seller, r.buyer, r.station, r.currency, pretty]
        .join(" ")
        .toLowerCase()
      if (!hay.includes(needle)) return false
    }
    return true
  })

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const clampedPage = Math.min(page, totalPages)
  const pageRows = filtered.slice((clampedPage - 1) * PAGE_SIZE, clampedPage * PAGE_SIZE)

  // Retired ?item=<full id> links keep working, filters included.
  if (legacyItem && !id) {
    const next = new URLSearchParams(params)
    next.delete("item")
    next.set("id", itemPageId(legacyItem))
    return <Navigate to={`/item?${next.toString()}${location.hash}`} replace />
  }

  if (spelled && spelled !== id) {
    const next = new URLSearchParams(params)
    next.set("id", spelled)
    return <Navigate to={`/item?${next.toString()}${location.hash}`} replace />
  }

  return (
    <Layout fetchedAtISO={pivot?.fetchedAtISO} planes={[makesPlane, itemPlane]}>
      <section className="hero hero-compact">
        <h1 className="hero-title">
          {pretty ? (
            <>
              <span className="item-title-lead">Everything about</span>{" "}
              <span className="accent">{pretty}</span>
            </>
          ) : (
            <>Pick an item</>
          )}
        </h1>
        <Card>
          <p className="hero-kicker">
            <Link to="/items" className="linklike" data-testid="back-to-items">
              ← Item directory
            </Link>
          </p>
          {id && !pivot && error && (
            <p className="hero-pill hero-pill-muted" data-testid="item-error">
              item history unavailable right now
            </p>
          )}
          {id && (
            <ItemAnswers
              pivot={pivot}
              failed={error}
              settled={idSettled}
              suggestion={suggestion}
              reference={reference}
              hasPriceSection={hasPriceSection}
              hasShelfSections={hasShelfSections}
              makes={makes}
              recipes={makesIndex}
              recipesFailed={!!makesPlane.error}
            />
          )}
          {tags.length > 0 && (
            <nav className="tag-links" aria-label="Tags" data-testid="item-tags">
              <span className="section-sub" aria-hidden="true">
                Tags
              </span>
              <ul>
                {tags.map((t) => (
                  <li key={t.tag}>
                    <Link className="chip" to={tagHref(t.tag)}>
                      {t.name}
                    </Link>
                  </li>
                ))}
              </ul>
            </nav>
          )}
          {pivot && (
            <p className="hero-pill" data-testid="item-pill">
              <span className="pulse-dot" aria-hidden="true" />
              {formatCount(pivot.tradeCount)} trades · {formatCount(pivot.craftQuantity)} made
              {pivot.tradeVolume ? ` · ${formatCount(pivot.tradeVolume)} spent on it` : ""}
            </p>
          )}
          <FreshnessNote plane="items" loadedAt={itemPlane.loadedAt} />
        </Card>
      </section>

      {!id && (
        <section>
          <Card as="p" className="empty-note" data-testid="item-missing">
            No item selected. Head to the{" "}
            <Link className="linklike" to="/items">
              item directory
            </Link>{" "}
            and pick one.
          </Card>
        </section>
      )}

      {id && (
        <h2 className="section-title" id="market">
          Market
        </h2>
      )}
      {idSettled && pivot && pivot.tradeCount === 0 && pivot.craftCount === 0 && (
        <section>
          <Card as="p" className="empty-note" data-testid="item-empty">
            Nobody has traded or crafted {pretty} on this server yet.
          </Card>
        </section>
      )}

      {/* What to ask and bid, from the sales this page holds. Credits are not converted. */}
      {pivot && hasPriceSection && (
        <section aria-labelledby="price-suggestion" data-testid="item-suggestion">
          <h2 className="section-title" id="price-suggestion" tabIndex={-1}>
            Suggested price
          </h2>
          <Card>
            <p className="section-sub">
              {reference && !suggestion ? "From past cycles" : "From what it sold for here"}
            </p>
            <CopyFactLink path="/item" params={{ id }} show="price" about="the suggested price" />
            {reference && !suggestion ? (
              <ReferencePrice norm={reference} item={pretty} sales={0} />
            ) : !suggestion ? (
              <Card as="p" className="empty-note" data-testid="item-suggestion-empty">
                No sale of {pretty} has a price yet, so there is nothing to suggest.
              </Card>
            ) : (
              <>
                <ul className="rank-rows" data-testid="item-suggestion-list">
                  <li>
                    <div className="rank-row">
                      <span className="rank-name">Price to ask</span>
                      <span className="rank-count">
                        <ItemPrice price={suggestion.ask} norm={pivot.norm} currency={POOLED_CURRENCY} suffix=" per unit" data-testid="item-suggestion-ask" />
                      </span>
                    </div>
                  </li>
                  <li>
                    <div className="rank-row">
                      <span className="rank-name">Price to bid</span>
                      <span className="rank-count">
                        <ItemPrice price={suggestion.bid} norm={pivot.norm} currency={POOLED_CURRENCY} suffix=" per unit" data-testid="item-suggestion-bid" />
                      </span>
                    </div>
                  </li>
                </ul>
                <Card as="p" className="empty-note" data-testid="item-suggestion-basis">
                  Ask is the middle sale price. A quarter of the sales went for less than the bid.{" "}
                  Based on {formatCount(suggestion.sales)} sale{suggestion.sales === 1 ? "" : "s"} in{" "}
                  {suggestion.currencies === 1 ? "one shop credit" : `${formatCount(suggestion.currencies)} shop credits`},
                  {suggestion.low === suggestion.high ? ` all at ${formatMoney(suggestion.low)}` : ` from ${formatMoney(suggestion.low)} to ${formatMoney(suggestion.high)} each`}.
                  {suggestion.currencies > 1 &&
                    " Each store prices in its own credit and the server has no exchange rate between them, so they are taken at face value."}
                  {suggestion.sales < 5 && " That is few sales, so treat it as a guess."}
                </Card>
                {reference && <ReferencePrice norm={reference} item={pretty} sales={suggestion.sales} />}
              </>
            )}
          </Card>
        </section>
      )}

      {/* Actionable summary — should I craft it, where do I buy it, who buys it. */}
      {pivot && summary && hasShelfSections && (
        <section className="summary-cols" data-testid="item-summary">
          <div>
            <h2 className="section-title">Who can make it</h2>
            <Card>
              {summary.crafters.length === 0 ? (
                <Card as="p" className="empty-note">Nobody has been seen crafting it yet.</Card>
              ) : (
                <ul className="rank-rows" data-testid="item-crafters">
                  {summary.crafters.map((c) => {
                    const max = Math.max(...summary.crafters.map((x) => x.quantity), 1)
                    return (
                      <li key={c.name}>
                        <button className="rank-row" onClick={() => update({ actor: c.name, type: "craft" })}>
                          <span className="rank-name">{c.name}</span>
                          <span className="rank-count">
                            {/* Confirmed floor - older history rolls up server-side
                              without item detail (eco-app#131). */}
                            crafted {formatCount(c.quantity)}+ time{c.quantity === 1 ? "" : "s"} ·{" "}
                            {formatCount(c.events)} logged craft
                            {c.events === 1 ? "" : "s"}
                          </span>
                          <span className="rank-bar" style={{ width: `${(c.quantity / max) * 100}%` }} />
                        </button>
                      </li>
                    )
                  })}
                </ul>
              )}
            </Card>
          </div>
          <div>
            <h2 className="section-title" id="where-to-buy" tabIndex={-1}>
              Where to buy it
            </h2>
            <Card>
              <p className="section-sub">
                {summary.live ? "On sale now" : "From past sales"}
              </p>
              <CopyFactLink path="/item" params={{ id }} show="sale" about="what is on sale" />
              {summary.supply.offers.length === 0 ? (
                <Card as="p" className="empty-note">Nobody is selling it right now.</Card>
              ) : (
                <>
                  <p className="hero-pill" data-testid="item-supply-total">
                    {formatCount(summary.supply.totalQuantity)}
                    {summary.supply.capped ? "+" : ""} in stock across{" "}
                    {formatCount(summary.supply.storeCount)} store
                    {summary.supply.storeCount === 1 ? "" : "s"}
                  </p>
                  <ul className="rank-rows" data-testid="item-supply">
                    {summary.supply.offers.map((o, i) => (
                      <li key={`${o.store}-${i}`}>
                        <div className="rank-row">
                          <span className="rank-name"><EcoRichText text={o.store} /></span>
                          <span className="rank-count">
                            <ItemPrice
                              price={o.price}
                              norm={o.norm ?? pivot?.norm}
                              currency={o.currency}
                              showCurrency
                              suffix={o.quantity !== null ? `, ${formatCount(o.quantity)} in stock` : ""}
                            />
                          </span>
                        </div>
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </Card>
          </div>
          <div>
            <h2 className="section-title" id="who-is-buying" tabIndex={-1}>
              Who is buying
            </h2>
            <Card>
              <CopyFactLink path="/item" params={{ id }} show="buy" about="who is buying" />
              {summary.demand.offers.length === 0 ? (
                <Card as="p" className="empty-note">Nobody is asking to buy it right now.</Card>
              ) : (
                <>
                  <p className="hero-pill" data-testid="item-demand-total">
                    {formatCount(summary.demand.totalQuantity)}
                    {summary.demand.capped ? "+" : ""} wanted across{" "}
                    {formatCount(summary.demand.storeCount)} buyer
                    {summary.demand.storeCount === 1 ? "" : "s"}
                  </p>
                  <ul className="rank-rows" data-testid="item-demand">
                    {summary.demand.offers.map((o, i) => (
                      <li key={`${o.store}-${i}`}>
                        <div className="rank-row">
                          <span className="rank-name"><EcoRichText text={o.owner || o.store} /></span>
                          <span className="rank-count">
                            <ItemPrice
                              price={o.price}
                              norm={o.norm ?? pivot?.norm}
                              currency={o.currency}
                              showCurrency
                              suffix={o.quantity !== null ? `, wants ${formatCount(o.quantity)}` : ""}
                            />
                          </span>
                        </div>
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </Card>
          </div>
        </section>
      )}

      {id && (
        <section aria-labelledby="how-to-make" data-testid="item-recipes">
          <h2 className="section-title" id="how-to-make" tabIndex={-1}>
            How to make it
          </h2>
          <Card>
            {makes.length > 0 && (
              <p className="section-sub">
                {makes.length} {makes.length === 1 ? "way" : "ways"} to make it
              </p>
            )}
            <CopyFactLink path="/item" params={{ id }} show="make" about="how to make it" />
            {!makesIndex && !makesPlane.error && <Card as="p" className="empty-note">Loading recipes…</Card>}
            {!makesIndex && makesPlane.error && (
              <Card as="p" className="empty-note" data-testid="item-recipes-error">
                Recipes can't load right now. Try again in a minute.
              </Card>
            )}
            {idSettled && makesIndex && makes.length === 0 && (
              <Card as="p" className="empty-note" data-testid="item-no-recipe">
                No recipe makes {pretty} as its main product.
              </Card>
            )}
          </Card>
          {roiRows.length > 1 && <RoiCompare rows={roiRows} />}
          {makesIndex && makes.length > 0 && (
            <div className="recipe-cards">
              {makes.map((r, i) => (
                <RecipeCard
                  key={r.name}
                  recipe={r}
                  index={makesIndex}
                  main={i === 0 && makes.length > 1}
                  roi={roiBy.get(r.name)}
                />
              ))}
            </div>
          )}
        </section>
      )}

      {id && (
        <section aria-labelledby="used-in" data-testid="item-used-in">
          <h2 className="section-title" id="used-in">
            What it's used in
          </h2>
          <Card>
            {model && model.usedIn.length > 0 && (
              <p className="section-sub">
                Used in {model.usedIn.length} {model.usedIn.length === 1 ? "recipe" : "recipes"}
              </p>
            )}
            {!wantGraph && (
              <button className="button" onClick={() => setWantGraph(true)} data-testid="item-load-uses">
                Show what uses {pretty}
              </button>
            )}
            {wantGraph && !model && !graphPlane.error && <Card as="p" className="empty-note">Loading every recipe…</Card>}
            {wantGraph && graphPlane.error && (
              <Card as="p" className="empty-note" data-testid="item-uses-error">
                Recipes can't load right now. Try again in a minute.
              </Card>
            )}
            {model && model.usedIn.length === 0 && <Card as="p" className="empty-note">No recipe uses {pretty}.</Card>}
            {model && model.usedIn.length > 0 && (
              <>
                <RecipeLinks recipes={model.usedIn.slice(0, USED_IN_SHOWN)} testId="item-used-in-list" via={tags} />
                {model.usedIn.length > USED_IN_SHOWN && (
                  <p>
                    <Link className="linklike" to={`/recipes?ingredient=${encodeURIComponent(item)}`}>
                      See all {model.usedIn.length} in the recipe directory →
                    </Link>
                  </p>
                )}
              </>
            )}
            {model && model.byproductOf.length > 0 && (
              <>
                <h3 className="section-title-sm">Also comes out of</h3>
                <RecipeLinks recipes={model.byproductOf} testId="item-byproduct-of" />
              </>
            )}
          </Card>
        </section>
      )}

      {/* Merged reverse-chrono feed with search / actor / type filters + paging. */}
      {pivot && pivot.feed.length > 0 && (
        <section>
          <h2 className="section-title">
            Timeline
          </h2>
          <Card>
            <p className="section-sub">
              {formatCount(filtered.length)} event{filtered.length === 1 ? "" : "s"}
              {pivot.feedTruncated ? "+, repeats grouped" : ", repeats grouped"}
            </p>
            <div className="filter-row" data-testid="item-filters">
              <input
                className="filter-input"
                type="search"
                placeholder="Search the timeline by name, station, or currency…"
                value={q}
                onChange={(e) => update({ q: e.target.value })}
                data-testid="item-filter"
              />
              <select
                className="filter-select"
                value={actor}
                onChange={(e) => update({ actor: e.target.value })}
                data-testid="item-actor-filter"
                aria-label="Filter by player"
              >
                <option value="">Anyone</option>
                {actors.map((a) => (
                  <option key={a} value={a}>
                    {a}
                  </option>
                ))}
              </select>
              <select
                className="filter-select"
                value={type}
                onChange={(e) => update({ type: e.target.value })}
                data-testid="item-type-filter"
                aria-label="Filter by kind of event"
              >
                <option value="all">All events</option>
                <option value="craft">Crafts</option>
                <option value="trade">Trades</option>
              </select>
              {(q || actor || type !== "all") && (
                <button
                  className="button"
                  onClick={() => update({ q: "", actor: "", type: "" })}
                  data-testid="item-clear"
                >
                  Clear
                </button>
              )}
            </div>
            {pageRows.length === 0 ? (
              <Card as="p" className="empty-note" data-testid="item-no-match">
                No events match these filters.
              </Card>
            ) : (
              <ul className="pivot-lines" data-testid="item-feed">
                {pageRows.map((row, i) => (
                  <FeedLine key={`${row.kind}-${row.time}-${i}`} row={row} item={pretty} now={now} norm={pivot?.norm} />
                ))}
              </ul>
            )}
            {totalPages > 1 && (
              <div className="pager" data-testid="item-pager">
                <button
                  className="button"
                  disabled={clampedPage <= 1}
                  onClick={() => update({ page: String(clampedPage - 1) })}
                  data-testid="item-prev"
                >
                  ← Newer
                </button>
                <span className="pager-status">
                  Page {clampedPage} of {totalPages}
                </span>
                <button
                  className="button"
                  disabled={clampedPage >= totalPages}
                  onClick={() => update({ page: String(clampedPage + 1) })}
                  data-testid="item-next"
                >
                  Older →
                </button>
              </div>
            )}
          </Card>
        </section>
      )}

      {pivot && pivot.warnings.length > 0 && (
        <Card as="section">
          <ul className="warn-list" data-testid="item-warnings">
            {pivot.warnings.map((w) => (
              <li key={w}>⚠ {w}</li>
            ))}
          </ul>
        </Card>
      )}
    </Layout>
  )
}

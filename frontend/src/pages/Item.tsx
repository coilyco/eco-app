import Card from "../components/Card"
import { useEffect, useState } from "react"
import { Link, Navigate, useLocation, useSearchParams } from "react-router-dom"
import CopyFactLink from "../components/CopyFactLink"
import Disclosure from "../components/Disclosure"
import EcoRichText from "../components/EcoRichText"
import FreshnessNote from "../components/FreshnessNote"
import ItemAnswers from "../components/ItemAnswers"
import ItemPrice from "../components/ItemPrice"
import ItemPriceList from "../components/ItemPriceList"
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
import { hasNoPastSales, isTypicalCycle, POOLED_CURRENCY, typicalSpan, type PriceNorm } from "../lib/priceNorm"
import { volumeClass } from "../lib/priceList"
import { suggestPrice } from "../lib/priceSuggestion"
import { useFreshData } from "../lib/useFreshData"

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

function runTail(row: ItemFeedRow): string {
  if (row.runCount <= 1) return ""
  const noun = row.kind === "craft" ? "crafts" : "trades"
  return ` (${formatCount(row.runCount)} ${noun} over ${formatDuration(row.spanSeconds)})`
}

// Compressed runs sum their quantity, so "crafted 100 Hewn Log" is the whole run. Feed rows and offers share the pivot's one item-level norm.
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

// Keyed ?id=<item id minus "Item">. Search / actor / type filters and the page are deep-linkable (?q= ?actor= ?type= ?page=), and /recipe?id= lands on its card here by anchor.
// The day-0 suggestion: what the item went for in past cycles, since this cycle's own sales are not there yet.
function ReferencePrice({ norm, sales: thisCycle, besideSuggestion = false }: { norm: PriceNorm; sales: number; besideSuggestion?: boolean }) {
  const price = norm.referencePrice as number
  const typical = isTypicalCycle(norm)
  const span = typical ? typicalSpan(norm) : null
  // Under a suggestion, the ask and bid rows already print "typical cycle <price>" (describeNorm, pooled state), so the same figure is not a third row.
  const priceShownAbove = besideSuggestion && typical && norm.basis !== null && norm.n !== 0
  const stage = norm.basis === "stage" && norm.stage ? ` at ${norm.stage}` : ""
  const unit = typical ? "credits" : (norm.referenceCurrency ?? "credits")
  const row = (name: string, value: string, testId: string) => (
    <li>
      <div className="rank-row">
        <span className="rank-name">{name}</span>
        <span className="rank-count" data-testid={testId}>
          {value}
        </span>
      </div>
    </li>
  )
  return (
    <ul className="rank-rows" data-testid="item-reference-list">
      {!priceShownAbove && row(`${typical ? "Typical past price" : "Usual price"}${stage}`, `${formatMoney(price)} ${unit} per unit`, "item-reference-price")}
      {span && row("Range across past cycles", `${formatMoney(span[0])} to ${formatMoney(span[1])} credits`, "item-reference-range")}
      {row("Past sales", `${formatCount(norm.n)}${norm.cycles ? ` over ${formatCount(norm.cycles)} cycles` : ""}`, "item-reference-basis")}
      {row("Sales this cycle", formatCount(thisCycle), "item-reference-now")}
    </ul>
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

  // Each recipe's ROI at typical market prices. Keyed by the product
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
  // page, which never waits for it.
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

  // `item` is in the deps, so a pivot and an error always belong to the item in the URL. Refresh contract lives in freshness.ts.
  const itemPlane = useFreshData(
    "items",
    (signal) => (item ? fetchItemPivot(item, signal) : Promise.resolve(null)),
    [item],
  )
  const fetched: ItemPivot | null = itemPlane.data
  const erroredItem = itemPlane.error ? item : null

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
  const volume = volumeClass(pivot?.typicalCycleSales)
  const anchor = hash.slice(1)
  const suggestion = pivot ? suggestPrice(pivot.trades) : null
  // Too few sales this cycle to trust: past cycles' reference stands in, or sits
  // beside a suggestion one sale could set.
  const thinSales = suggestion ? suggestion.sales : 0
  const reference = pivot && thinSales < 5 && pivot.norm?.referencePrice != null ? pivot.norm : null
  const hasPriceSection = !!pivot && (pivot.tradeCount > 0 || !!reference)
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
              volume={volume}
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
                    <Link className="k-btn" to={tagHref(t.tag)}>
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
          <Card as="p" className="k-empty empty-note" data-testid="item-missing">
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
          <Card as="p" className="k-empty empty-note" data-testid="item-empty">
            Nobody has traded or crafted {pretty} on this server yet.
          </Card>
        </section>
      )}

      {/* Low volume leads with the plain numbers and keeps every aggregate (ask, bid, typical price) off the page. */}
      {pivot && volume === "low" && <ItemPriceList item={item} label={pretty} volume={volume} />}

      {/* What to ask and bid, from the sales this page holds. Credits are not converted. */}
      {pivot && hasPriceSection && volume !== "low" && (
        <Disclosure
          id="price-suggestion"
          title="Suggested price"
          meta={suggestion ? `ask ${formatMoney(suggestion.ask)}` : undefined}
          defaultOpen
          forced={anchor === "price-suggestion"}
          testId="item-suggestion"
        >
          <CopyFactLink path="/item" params={{ id }} show="price" about="the suggested price" />
          {reference && !suggestion ? (
            <ReferencePrice norm={reference} sales={0} />
          ) : !suggestion ? (
            <Card as="p" className="k-empty empty-note" data-testid="item-suggestion-empty">
              No sale of {pretty} has a price yet.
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
                <li>
                  <div className="rank-row">
                    <span className="rank-name">Sales this cycle</span>
                    <span className="rank-count" data-testid="item-suggestion-basis">
                      {formatCount(suggestion.sales)}
                      {suggestion.low === suggestion.high ? `, all at ${formatMoney(suggestion.low)}` : `, ${formatMoney(suggestion.low)} to ${formatMoney(suggestion.high)} each`}
                    </span>
                  </div>
                </li>
                {suggestion.currencies > 1 && (
                  <li>
                    <div className="rank-row">
                      <span className="rank-name">Shop credits, taken at face value</span>
                      <span className="rank-count" data-testid="item-suggestion-credits">
                        {formatCount(suggestion.currencies)}
                      </span>
                    </div>
                  </li>
                )}
              </ul>
              {suggestion.sales < 5 && (
                <p className="section-sub" data-testid="item-suggestion-few">
                  Few sales, a guess.
                </p>
              )}
              {reference && <ReferencePrice norm={reference} sales={suggestion.sales} besideSuggestion />}
              {hasNoPastSales(pivot.norm) && (
                <p className="section-sub" data-testid="item-no-history">
                  No past cycle sold {pretty}.
                </p>
              )}
            </>
          )}
        </Disclosure>
      )}

      {pivot && volume !== "low" && <ItemPriceList item={item} label={pretty} volume={volume} />}

      {/* Actionable summary: where to buy it, who buys it, who can make it. */}
      {pivot && summary && hasShelfSections && (
        <div className="disclosure-stack" data-testid="item-summary">
          <Disclosure
            id="where-to-buy"
            title="Where to buy it"
            meta={summary.supply.offers.length ? `${formatCount(summary.supply.storeCount)} store${summary.supply.storeCount === 1 ? "" : "s"}` : "none"}
            defaultOpen
            forced={anchor === "where-to-buy"}
          >
            <p className="section-sub">{summary.live ? "On sale now" : "From past sales"}</p>
            <CopyFactLink path="/item" params={{ id }} show="sale" about="what is on sale" />
            {summary.supply.offers.length === 0 ? (
              <Card as="p" className="k-empty empty-note">Nobody is selling it right now.</Card>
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
          </Disclosure>
          <Disclosure
            id="who-is-buying"
            title="Who is buying"
            meta={summary.demand.offers.length ? `${formatCount(summary.demand.storeCount)} buyer${summary.demand.storeCount === 1 ? "" : "s"}` : "none"}
            defaultOpen
            forced={anchor === "who-is-buying"}
          >
            <CopyFactLink path="/item" params={{ id }} show="buy" about="who is buying" />
            {summary.demand.offers.length === 0 ? (
              <Card as="p" className="k-empty empty-note">Nobody is asking to buy it right now.</Card>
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
          </Disclosure>
          <Disclosure
            id="who-can-make-it"
            title="Who can make it"
            meta={summary.crafters.length ? formatCount(summary.crafters.length) : "nobody yet"}
            defaultOpen={false}
          >
            {summary.crafters.length === 0 ? (
              <Card as="p" className="k-empty empty-note">Nobody has been seen crafting it yet.</Card>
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
          </Disclosure>
        </div>
      )}

      {id && (
        <Disclosure
          id="how-to-make"
          title="How to make it"
          meta={makes.length > 0 ? `${makes.length} way${makes.length === 1 ? "" : "s"}` : undefined}
          defaultOpen={false}
          forced={anchor === "how-to-make" || anchor.startsWith("recipe-")}
          testId="item-recipes"
        >
          <CopyFactLink path="/item" params={{ id }} show="make" about="how to make it" />
          {!makesIndex && !makesPlane.error && <Card as="p" className="k-empty empty-note">Loading recipes…</Card>}
          {!makesIndex && makesPlane.error && (
            <Card as="p" className="k-empty empty-note" data-testid="item-recipes-error">
              Recipes can't load right now. Try again in a minute.
            </Card>
          )}
          {idSettled && makesIndex && makes.length === 0 && (
            <Card as="p" className="k-empty empty-note" data-testid="item-no-recipe">
              No recipe makes {pretty} as its main product.
            </Card>
          )}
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
        </Disclosure>
      )}

      {id && (
        <Disclosure
          id="used-in"
          title="What it's used in"
          meta={model ? `${model.usedIn.length} recipe${model.usedIn.length === 1 ? "" : "s"}` : undefined}
          defaultOpen={false}
          forced={anchor === "used-in"}
          testId="item-used-in"
        >
          {!wantGraph && (
            <button className="k-btn" onClick={() => setWantGraph(true)} data-testid="item-load-uses">
              Show what uses {pretty}
            </button>
          )}
          {wantGraph && !model && !graphPlane.error && <Card as="p" className="k-empty empty-note">Loading every recipe…</Card>}
          {wantGraph && graphPlane.error && (
            <Card as="p" className="k-empty empty-note" data-testid="item-uses-error">
              Recipes can't load right now. Try again in a minute.
            </Card>
          )}
          {model && model.usedIn.length === 0 && <Card as="p" className="k-empty empty-note">No recipe uses {pretty}.</Card>}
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
        </Disclosure>
      )}

      {/* Merged reverse-chrono feed with search / actor / type filters + paging. */}
      {pivot && pivot.feed.length > 0 && (
        <Disclosure
          id="timeline"
          title="Timeline"
          meta={`${formatCount(filtered.length)} event${filtered.length === 1 ? "" : "s"}${pivot.feedTruncated ? "+" : ""}`}
          defaultOpen={volume === "low"}
          forced={!!(q || actor || type !== "all" || page > 1)}
          testId="item-timeline"
        >
          <div className="filter-row" data-testid="item-filters">
            <input
              className="k-input filter-input"
              type="search"
              placeholder="Search the timeline by name, station, or currency…"
              value={q}
              onChange={(e) => update({ q: e.target.value })}
              data-testid="item-filter"
            />
            <select
              className="k-select filter-select"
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
              className="k-select filter-select"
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
                className="k-btn"
                onClick={() => update({ q: "", actor: "", type: "" })}
                data-testid="item-clear"
              >
                Clear
              </button>
            )}
          </div>
          {pageRows.length === 0 ? (
            <Card as="p" className="k-empty empty-note" data-testid="item-no-match">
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
                className="k-btn"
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
                className="k-btn"
                disabled={clampedPage >= totalPages}
                onClick={() => update({ page: String(clampedPage + 1) })}
                data-testid="item-next"
              >
                Older →
              </button>
            </div>
          )}
        </Disclosure>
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

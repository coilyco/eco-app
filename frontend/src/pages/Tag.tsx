import { useState } from "react"
import { Link, Navigate, useLocation, useSearchParams } from "react-router-dom"
import CopyFactLink from "../components/CopyFactLink"
import FreshnessNote from "../components/FreshnessNote"
import ItemLink from "../components/ItemLink"
import ItemPrice from "../components/ItemPrice"
import Layout from "../components/Layout"
import { loadCatalog } from "../lib/itemLookup"
import { spacedName, tagById, type CatalogItem } from "../lib/itemSearch"
import { fetchItemPivot, type ItemPivot } from "../lib/itemsApi"
import { formatCount, formatMoney } from "../lib/format"
import { isTypicalCycle, type PriceNorm } from "../lib/priceNorm"
import { useFreshData } from "../lib/useFreshData"

// Each member costs one pivot read, and the broadest tags hold over a thousand.
const SHOWN = 30
const AT_ONCE = 4

// A member whose read failed maps to null, so one bad item cannot blank the list.
async function fetchMembers(ids: string[], signal: AbortSignal): Promise<Map<string, ItemPivot | null>> {
  const out = new Map<string, ItemPivot | null>()
  const queue = [...ids]
  await Promise.all(
    Array.from({ length: AT_ONCE }, async () => {
      for (let id = queue.shift(); id !== undefined; id = queue.shift()) {
        out.set(id, await fetchItemPivot(id, signal).catch(() => null))
      }
    }),
  )
  return out
}

function Usual({ norm }: { norm: PriceNorm | null | undefined }) {
  if (norm?.referencePrice == null) return <span className="section-sub">no past sales yet</span>
  const typical = isTypicalCycle(norm)
  return (
    <>
      {formatMoney(norm.referencePrice)} {typical ? "credits" : (norm.referenceCurrency ?? "credits")}
      {typical && <span className="section-sub"> · typical past cycle</span>}
    </>
  )
}

// The lowest number on a shelf now. Stores price in their own credit with no
// exchange rate between them, so the currency prints beside it.
function OnSale({ pivot }: { pivot: ItemPivot }) {
  const offers = pivot.summary.live ? pivot.summary.supply.offers.filter((o) => o.price !== null) : []
  if (!offers.length) return <span className="section-sub">not on sale</span>
  const low = offers.reduce((a, b) => ((b.price as number) < (a.price as number) ? b : a))
  const { totalQuantity, storeCount, capped } = pivot.summary.supply
  return (
    <>
      <ItemPrice price={low.price} norm={low.norm ?? pivot.norm} currency={low.currency} showCurrency />
      <span className="section-sub">
        {" "}
        · {stock(totalQuantity, capped)} in {stores(storeCount)}
      </span>
    </>
  )
}

const stock = (quantity: number, capped?: boolean) => `${formatCount(quantity)}${capped ? "+" : ""}`
const stores = (n: number) => `${formatCount(n)} store${n === 1 ? "" : "s"}`

// The members on screen, added up. A store selling two of them counts once.
function OnSaleTotal({ pivots }: { pivots: (ItemPivot | null)[] }) {
  const names = new Set<string>()
  let quantity = 0
  // A member unread, or read without the live shelves, is no basis for "none on sale".
  if (pivots.some((p) => !p?.summary.live)) return null
  for (const pivot of pivots as ItemPivot[]) {
    const offers = pivot.summary.supply.offers.filter((o) => o.price !== null)
    if (!offers.length) continue
    quantity += pivot.summary.supply.totalQuantity
    for (const o of offers) names.add(o.store)
  }
  return (
    <p className="hero-pill" data-testid="tag-on-sale">
      {names.size ? `${formatCount(quantity)} on sale now across ${stores(names.size)}` : "None on sale right now"}
    </p>
  )
}

function Members({ tag, members }: { tag: string; members: CatalogItem[] }) {
  const [all, setAll] = useState(false)
  const shown = all ? members : members.slice(0, SHOWN)
  const plane = useFreshData(
    "items",
    (signal) => fetchMembers(shown.map((m) => m.id), signal),
    [shown.map((m) => m.id).join()],
  )

  return (
    <section aria-labelledby="tag-members">
      <h2 className="section-title" id="tag-members">
        Prices{" "}
        <span className="section-sub">
          (showing {shown.length}
          {members.length > shown.length ? ` of ${members.length}` : ""})
        </span>
      </h2>
      <FreshnessNote plane="items" loadedAt={plane.loadedAt} />
      {plane.data && <OnSaleTotal pivots={shown.map((m) => plane.data?.get(m.id) ?? null)} />}
      <CopyFactLink path="/tag" params={{ id: tag }} show="price" about="typical prices" other="show=sale leads with stock." />
      <ul className="tag-prices" data-testid="tag-list">
        {shown.map((m) => {
          const pivot = plane.data?.get(m.id)
          const waiting = <span className="section-sub">{pivot === null || plane.error ? "unavailable" : "loading…"}</span>
          return (
            <li key={m.id} className="tag-price" data-testid="tag-row">
              <ItemLink className="linklike tag-price__name" item={m.id}>
                {m.name}
              </ItemLink>
              <dl>
                <div>
                  <dt>Usual price</dt>
                  <dd>{pivot ? <Usual norm={pivot.norm} /> : waiting}</dd>
                </div>
                <div>
                  <dt>Cheapest on sale now</dt>
                  <dd>{pivot ? <OnSale pivot={pivot} /> : waiting}</dd>
                </div>
              </dl>
            </li>
          )
        })}
      </ul>
      {members.length > shown.length && (
        <button type="button" className="button" onClick={() => setAll(true)} data-testid="tag-show-all">
          Show all {members.length}
        </button>
      )}
    </section>
  )
}

// One page per tag (COI-4518), keyed ?id=<tag>. A recipe asking for "Wood" takes
// any member, so the question "what is wood log worth" is answered per member.
export default function Tag() {
  const [params] = useSearchParams()
  const id = params.get("id") ?? ""
  const plane = useFreshData("recipes", () => loadCatalog())
  const location = useLocation()
  const tag = plane.data ? tagById(plane.data, id) : null
  const name = tag?.name ?? spacedName(id)

  if (tag && tag.tag !== id) {
    const next = new URLSearchParams(params)
    next.set("id", tag.tag)
    return <Navigate to={`/tag?${next.toString()}${location.hash}`} replace />
  }

  return (
    <Layout>
      <section className="hero hero-compact">
        <p className="hero-kicker">Item tag</p>
        <h1 className="hero-title">
          {id ? (
            <>
              Any <span className="accent">{name}</span>
            </>
          ) : (
            <>Pick a tag</>
          )}
        </h1>
        {tag && (
          <p className="hero-tagline">
            A recipe that asks for {tag.name} takes any of these {tag.members.length} items.
          </p>
        )}
      </section>

      {!plane.data && !plane.error && <p className="empty-note">Loading the tag…</p>}
      {!plane.data && plane.error && (
        <p className="empty-note" data-testid="tag-error">
          Tags can't load right now. Try again in a minute.
        </p>
      )}
      {plane.data && !tag && (
        <p className="empty-note" data-testid="tag-unknown">
          No tag is called “{name}”. Search above, or browse the{" "}
          <Link className="linklike" to="/items">
            item directory
          </Link>
          .
        </p>
      )}
      {tag && <Members key={tag.tag} tag={tag.tag} members={tag.members} />}
    </Layout>
  )
}

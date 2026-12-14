import Card from "../components/Card"
import { useState } from "react"
import { Link, Navigate, useLocation, useSearchParams } from "react-router-dom"
import CopyFactLink from "../components/CopyFactLink"
import EcoRichText from "../components/EcoRichText"
import FreshnessNote from "../components/FreshnessNote"
import ItemLink from "../components/ItemLink"
import ItemPrice from "../components/ItemPrice"
import Layout from "../components/Layout"
import { loadCatalog } from "../lib/itemLookup"
import { spacedName, tagById, type CatalogItem } from "../lib/itemSearch"
import { formatCount, formatMoney } from "../lib/format"
import { isTypicalCycle, type PriceNorm } from "../lib/priceNorm"
import { fetchTagPrices, type TagMember, type TagPrices } from "../lib/tagPricesApi"
import { useFreshData, type FreshData } from "../lib/useFreshData"

// The broadest tags hold over a thousand items, too many rows to draw at once.
// One read prices them all, so the totals cover every member either way.
const SHOWN = 100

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
function OnSale({ member, live }: { member: TagMember; live: boolean }) {
  if (!live) return <span className="section-sub">store stock unknown</span>
  const { offer, quantity } = member
  if (!offer) return <span className="section-sub">not on sale</span>
  return (
    <>
      <ItemPrice price={offer.price} norm={offer.norm ?? member.norm} currency={offer.currency} showCurrency />
      <span className="section-sub">
        {" "}
        · {formatCount(quantity)} in {stores(member.stores.length)}
      </span>
    </>
  )
}

const stores = (n: number) => `${formatCount(n)} store${n === 1 ? "" : "s"}`

// Every member added up. A store selling two of them counts once.
function OnSaleTotal({ prices }: { prices: TagPrices }) {
  if (!prices.live) return null
  const names = new Set(prices.members.flatMap((m) => m.stores))
  const quantity = prices.members.reduce((sum, m) => sum + m.quantity, 0)
  return (
    <p className="hero-pill" data-testid="tag-on-sale">
      {names.size ? `${formatCount(quantity)} on sale now across ${stores(names.size)}` : "None on sale right now"}
    </p>
  )
}

// The one number for "what is a Crop worth" (COI-4532). Only typical past cycle
// prices go in, since a price in one store's credit cannot be averaged with it.
function TagPrice({ name, prices }: { name: string; prices: TagPrices }) {
  const { members } = prices
  const usual = members
    .flatMap((member) =>
      member.norm?.referencePrice != null && isTypicalCycle(member.norm) ? [member.norm.referencePrice] : [],
    )
    .sort((a, b) => a - b)
  const mid = usual.length >> 1
  const median = usual.length % 2 ? usual[mid] : (usual[mid - 1] + usual[mid]) / 2
  const offers = members.flatMap((member) => (member.offer ? [{ member, offer: member.offer }] : []))
  const low = offers.length ? offers.reduce((a, b) => (b.offer.price < a.offer.price ? b : a)) : null

  return (
    <div className="stats tag-summary" data-testid="tag-price-summary">
      <Card className="stat">
        <p className="stat-label">A {name} usually sells for</p>
        <p className="stat-value">{usual.length ? `${formatMoney(median)} credits` : "No past price"}</p>
        <p className="stat-detail">
          {usual.length
            ? `Median of typical past cycle prices, ${formatMoney(usual[0])} to ${formatMoney(usual[usual.length - 1])}. ${usual.length} of ${members.length} items have one.`
            : `None of the ${members.length} items has sold in a past cycle.`}
        </p>
      </Card>
      <Card className="stat">
        <p className="stat-label">Cheapest {name} on sale now</p>
        {low ? (
          <>
            <p className="stat-value">
              <ItemPrice price={low.offer.price} norm={low.offer.norm ?? low.member.norm} currency={low.offer.currency} showCurrency />
            </p>
            <p className="stat-detail">
              <ItemLink className="linklike" item={low.member.item}>
                {low.member.name}
              </ItemLink>{" "}
              at <EcoRichText text={low.offer.store} />
            </p>
          </>
        ) : (
          <p className="stat-value">{prices.live ? "None right now" : "Unknown"}</p>
        )}
      </Card>
    </div>
  )
}

function Members({
  tag,
  members,
  plane,
}: {
  tag: string
  members: CatalogItem[]
  plane: FreshData<TagPrices>
}) {
  const [all, setAll] = useState(false)
  const prices = plane.data
  const byId = new Map(prices?.members.map((m) => [m.item, m]))
  // What can be bought leads, cheapest first: alphabetically a broad tag's few
  // stocked items hid among hundreds, some past the first 100 (COI-4723).
  const price = (m: CatalogItem) => (prices?.live ? byId.get(m.id)?.offer?.price : undefined)
  const stocked = members.filter((m) => price(m) !== undefined).sort((a, b) => price(a)! - price(b)!)
  const ordered = [...stocked, ...members.filter((m) => price(m) === undefined)]
  const shown = all ? ordered : ordered.slice(0, SHOWN)
  const onSale = shown.slice(0, stocked.length)
  const rest = shown.slice(stocked.length)

  const row = (m: CatalogItem) => {
    const member = byId.get(m.id)
    const waiting = <span className="section-sub">{prices || plane.error ? "unavailable" : "loading…"}</span>
    return (
      <li key={m.id} className="tag-price" data-testid="tag-row">
        <ItemLink className="linklike tag-price__name" item={m.id}>
          {m.name}
        </ItemLink>
        <dl>
          <div>
            <dt>Usual price</dt>
            <dd>{member ? <Usual norm={member.norm} /> : waiting}</dd>
          </div>
          <div>
            <dt>Cheapest on sale now</dt>
            <dd>{member && prices ? <OnSale member={member} live={prices.live} /> : waiting}</dd>
          </div>
        </dl>
      </li>
    )
  }

  return (
    <section aria-labelledby="tag-members">
      <h2 className="section-title" id="tag-members">
        Prices
      </h2>
      <Card>
        <p className="section-sub">
          Showing {shown.length}
          {members.length > shown.length ? ` of ${members.length}` : ""}
        </p>
        <FreshnessNote plane="items" loadedAt={plane.loadedAt} />
        {prices && <OnSaleTotal prices={prices} />}
        <CopyFactLink path="/tag" params={{ id: tag }} show="price" about="typical prices" other="show=sale leads with stock." />
        {onSale.length > 0 && (
          <>
            <h3 className="section-title-sm">On sale now, cheapest first</h3>
            <ul className="tag-prices" data-testid="tag-list-on-sale">
              {onSale.map(row)}
            </ul>
          </>
        )}
        {rest.length > 0 && (
          <>
            {onSale.length > 0 && <h3 className="section-title-sm">Everything else</h3>}
            <ul className="tag-prices" data-testid="tag-list">
              {rest.map(row)}
            </ul>
          </>
        )}
        {members.length > shown.length && (
          <button type="button" className="button" onClick={() => setAll(true)} data-testid="tag-show-all">
            Show all {members.length}
          </button>
        )}
      </Card>
    </section>
  )
}

// One page per tag (COI-4518), keyed ?id=<tag>. A recipe asking for "Wood" takes
// any member, so the question "what is wood log worth" is answered per member.
export default function Tag() {
  const [params] = useSearchParams()
  const id = params.get("id") ?? ""
  // Keyed by the tag, so one tag's prices never sit under another's name.
  return <TagView key={id.toLowerCase()} id={id} />
}

function TagView({ id }: { id: string }) {
  const [params] = useSearchParams()
  // Declared first so it is asked first: the headline needs nothing but this read.
  const prices = useFreshData("items", (signal) =>
    id ? fetchTagPrices(id, signal) : Promise.reject(new Error("no tag")),
  )
  const plane = useFreshData("recipes", () => loadCatalog())
  const location = useLocation()
  const tag = plane.data ? tagById(plane.data, id) : null
  // The price read names the tag and counts it, so neither waits for the catalog.
  const worth = plane.data && !tag ? null : prices.data
  const name = tag?.name ?? spacedName(worth?.tag ?? id)
  const size = tag?.members.length ?? worth?.members.length

  if (tag && tag.tag !== id) {
    const next = new URLSearchParams(params)
    next.set("id", tag.tag)
    return <Navigate to={`/tag?${next.toString()}${location.hash}`} replace />
  }

  return (
    <Layout planes={[plane]}>
      <section className="hero hero-compact">
        <h1 className="hero-title">
          {id ? (
            <>
              Any <span className="accent">{name}</span>
            </>
          ) : (
            <>Pick a tag</>
          )}
        </h1>
        <Card>
          <p className="hero-kicker">Item tag</p>
          {size !== undefined && (
            <p className="hero-tagline">
              A recipe that asks for {name} takes any of these {size} items.
            </p>
          )}
        </Card>
      </section>

      {!worth && !plane.data && !plane.error && <Card as="p" className="empty-note">Loading the tag…</Card>}
      {!plane.data && plane.error && (
        <Card as="p" className="empty-note" data-testid="tag-error">
          {worth ? "The item list" : "Tags"} can't load right now. Try again in a minute.
        </Card>
      )}
      {plane.data && !tag && (
        <Card as="p" className="empty-note" data-testid="tag-unknown">
          No tag is called “{name}”. Search above, or browse the{" "}
          <Link className="linklike" to="/items">
            item directory
          </Link>
          .
        </Card>
      )}
      {(worth || tag) && (
        <Card as="section" aria-label={`What a ${name} is worth`}>
          {worth ? (
            <TagPrice name={name} prices={worth} />
          ) : (
            <Card as="p" className="empty-note">
              {prices.error ? "Prices can't load right now. Try again in a minute." : "Loading prices…"}
            </Card>
          )}
        </Card>
      )}
      {tag && <Members tag={tag.tag} members={tag.members} plane={prices} />}
    </Layout>
  )
}

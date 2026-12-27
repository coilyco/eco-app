import { useState } from "react"
import Card from "./Card"
import ChartFrame from "./ChartFrame"
import { formatCount } from "../lib/format"
import { fetchItemPrices, type ItemPrices } from "../lib/itemPricesApi"
import { cycleLabel, groupKey, histogram, pagesFor, PRICE_PAGE_SIZE, priceRows } from "../lib/priceList"
import { useFreshData } from "../lib/useFreshData"
import { useSvgTextScale } from "../hooks/useSvgTextScale"

// Every sale price of one item as a bare number, with a histogram of the same numbers. Kai asked for plain numbers, so these deliberately skip ItemPrice and its norm note. The list loads when the reader asks: an item with thousands of sales is too heavy for the page every price links to.

const WIDTH = 720
const HEIGHT = 200
const BASE = 176
const TOP = 8

function Histogram({ prices, label }: { prices: number[]; label: string }) {
  const svgRef = useSvgTextScale<SVGSVGElement>()
  const bins = histogram(prices)
  const tallest = Math.max(...bins.map((b) => b.count), 1)
  const slot = WIDTH / Math.max(bins.length, 1)
  return (
    <ChartFrame
      above={[`${formatCount(prices.length)} prices`, `tallest bar ${formatCount(tallest)}`]}
      start={`${bins[0].low}`}
      end={`${bins[bins.length - 1].high}`}
    >
      <svg
        ref={svgRef}
        className="price-history-chart"
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label={`${label}: ${formatCount(prices.length)} sale prices from ${bins[0].low} to ${bins[bins.length - 1].high} in ${bins.length} equal ranges, the fullest holding ${formatCount(tallest)}`}
        data-testid="item-price-histogram"
      >
        {bins.map((b, i) => (
          <rect
            key={i}
            className="price-volume-bar"
            x={i * slot + 1}
            y={BASE - (b.count / tallest) * (BASE - TOP)}
            width={Math.max(slot - 2, 1)}
            height={(b.count / tallest) * (BASE - TOP)}
            data-testid="item-price-bar"
          >
            <title>{`${b.low.toFixed(4)} to ${b.high.toFixed(4)}: ${formatCount(b.count)}`}</title>
          </rect>
        ))}
      </svg>
    </ChartFrame>
  )
}

function Loaded({ data, label }: { data: ItemPrices; label: string }) {
  const [cycle, setCycle] = useState("")
  const [page, setPage] = useState(1)
  const rows = priceRows(data.groups, cycle)
  const totalPages = pagesFor(rows.length)
  const current = Math.min(page, totalPages)
  const shown = rows.slice((current - 1) * PRICE_PAGE_SIZE, current * PRICE_PAGE_SIZE)
  const first = rows.length === 0 ? 0 : (current - 1) * PRICE_PAGE_SIZE + 1

  return (
    <>
      <ul className="rank-rows" data-testid="item-price-sources">
        {data.groups.map((g) => (
          <li key={groupKey(g)}>
            <div className="rank-row">
              <span className="rank-name">{g.source === "live" ? `Trade ledger, ${cycleLabel(g)}` : `#eco-trades, ${cycleLabel(g)}`}</span>
              <span className="rank-count">
                {formatCount(g.prices.length)} price{g.prices.length === 1 ? "" : "s"}
              </span>
            </div>
          </li>
        ))}
      </ul>
      <Card as="p" className="empty-note" data-testid="item-price-note">
        Each price is what one unit sold for, in the currency of the store that sold it. Each cycle's players make their own currencies and none is converted.
        {data.rollupTrades > 0 &&
          ` ${formatCount(data.rollupTrades)} older trades of any item are only kept as hourly totals with no item or price, so they are not here.`}
      </Card>
      {data.groups.length > 1 && (
        <div className="filter-row">
          <select
            className="filter-select"
            value={cycle}
            onChange={(e) => {
              setCycle(e.target.value)
              setPage(1)
            }}
            aria-label="Show prices from one cycle"
            data-testid="item-price-cycle"
          >
            <option value="">All cycles</option>
            {data.groups.map((g) => (
              <option key={groupKey(g)} value={groupKey(g)}>
                {cycleLabel(g)}
              </option>
            ))}
          </select>
        </div>
      )}
      {rows.length === 0 ? (
        <Card as="p" className="empty-note" data-testid="item-price-empty">
          No price is on record for {label}.
        </Card>
      ) : (
        <>
          <Histogram prices={rows.map((r) => r.price)} label={label} />
          <p className="section-sub" data-testid="item-price-count">
            {formatCount(rows.length)} price{rows.length === 1 ? "" : "s"}, {formatCount(first)} to {formatCount(first + shown.length - 1)} shown, newest first
          </p>
          <ul className="price-list" data-testid="item-price-list">
            {shown.map((r, i) => (
              <li key={first + i}>
                <span className="price-list-number">{r.price}</span> <span className="section-sub">{r.cycle}</span>
              </li>
            ))}
          </ul>
          {totalPages > 1 && (
            <div className="pager" data-testid="item-price-pager">
              <button className="button" disabled={current <= 1} onClick={() => setPage(current - 1)} data-testid="item-price-prev">
                ← Newer
              </button>
              <span className="pager-status">
                Page {current} of {totalPages}
              </span>
              <button className="button" disabled={current >= totalPages} onClick={() => setPage(current + 1)} data-testid="item-price-next">
                Older →
              </button>
            </div>
          )}
        </>
      )}
    </>
  )
}

export default function ItemPriceList({ item, label }: { item: string; label: string }) {
  const [want, setWant] = useState(false)
  const plane = useFreshData("market", (signal) => (want ? fetchItemPrices(item, signal) : Promise.resolve(null)), [want, item])
  return (
    <section aria-labelledby="sale-prices" data-testid="item-prices">
      <h2 className="section-title" id="sale-prices" tabIndex={-1}>
        Every sale price
      </h2>
      <Card>
        {!want && (
          <button className="button" onClick={() => setWant(true)} data-testid="item-load-prices">
            Show every sale price of {label}
          </button>
        )}
        {want && !plane.data && !plane.error && <Card as="p" className="empty-note">Loading every sale price…</Card>}
        {want && plane.error && (
          <Card as="p" className="empty-note" data-testid="item-prices-error">
            The sale prices can't load right now. Try again in a minute.
          </Card>
        )}
        {plane.data && <Loaded key={item} data={plane.data} label={label} />}
      </Card>
    </section>
  )
}

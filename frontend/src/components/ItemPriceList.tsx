import { useState } from "react"
import Card from "./Card"
import ChartFrame from "./ChartFrame"
import Disclosure from "./Disclosure"
import { formatCount } from "../lib/format"
import { fetchItemPrices, type ItemPrices } from "../lib/itemPricesApi"
import { cycleLabel, groupKey, histogram, pagesFor, PRICE_PAGE_SIZE, priceRows, type VolumeClass } from "../lib/priceList"
import { useFreshData } from "../lib/useFreshData"
import { useSvgTextScale } from "../hooks/useSvgTextScale"

// Every sale price of one item as a bare number, and a histogram of the same numbers. Kai asked for plain numbers, so these skip ItemPrice and its norm note. Both sections load their data only once one of them is open, so a collapsed page costs nothing. A high-volume item leads with the chart and keeps the list closed, a low-volume item the other way round (docs/frontend/item-pages.md).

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

function Skipped({ data }: { data: ItemPrices }) {
  if (data.rollupTrades <= 0) return null
  return (
    <ul className="rank-rows" data-testid="item-price-sources">
      <li>
        <div className="rank-row">
          <span className="rank-name">Hourly totals, no price kept</span>
          <span className="rank-count">{formatCount(data.rollupTrades)}</span>
        </div>
      </li>
    </ul>
  )
}

function CycleSelect({ data, value, onChange }: { data: ItemPrices; value: string; onChange: (key: string) => void }) {
  if (data.groups.length < 2) return null
  return (
    <div className="filter-row">
      <select
        className="k-select filter-select"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        aria-label="Cycle"
        data-testid="item-price-cycle"
      >
        <option value="">All cycles</option>
        {data.groups.map((g) => (
          <option key={groupKey(g)} value={groupKey(g)}>
            {g.source === "live" ? `${cycleLabel(g)}, ledger` : `${cycleLabel(g)}, #eco-trades`} ({formatCount(g.prices.length)})
          </option>
        ))}
      </select>
    </div>
  )
}

export default function ItemPriceList({ item, label, volume }: { item: string; label: string; volume: VolumeClass }) {
  const [chartOpen, setChartOpen] = useState(false)
  const [listOpen, setListOpen] = useState(false)
  const [cycle, setCycle] = useState("")
  const [page, setPage] = useState(1)
  const want = chartOpen || listOpen
  const plane = useFreshData("market", (signal) => (want ? fetchItemPrices(item, signal) : Promise.resolve(null)), [want, item])
  const data = plane.data
  const rows = data ? priceRows(data.groups, cycle) : []
  const totalPages = pagesFor(rows.length)
  const current = Math.min(page, totalPages)
  const shown = rows.slice((current - 1) * PRICE_PAGE_SIZE, current * PRICE_PAGE_SIZE)
  const first = rows.length === 0 ? 0 : (current - 1) * PRICE_PAGE_SIZE + 1
  const meta = data ? `${formatCount(rows.length)} price${rows.length === 1 ? "" : "s"}` : undefined

  const pick = (key: string) => {
    setCycle(key)
    setPage(1)
  }
  const waiting = (
    <>
      {!data && !plane.error && <Card as="p" className="k-empty empty-note">Loading…</Card>}
      {plane.error && (
        <Card as="p" className="empty-note" data-testid="item-prices-error">
          The prices can't load right now. Try again in a minute.
        </Card>
      )}
    </>
  )
  const empty = data && rows.length === 0 && (
    <Card as="p" className="empty-note" data-testid="item-price-empty">
      No price on record.
    </Card>
  )

  const spread = (
    <Disclosure
      id="price-spread"
      title="Price spread"
      meta={meta}
      defaultOpen={volume !== "low"}
      onOpenChange={setChartOpen}
      testId="item-price-spread"
    >
      {waiting}
      {data && <CycleSelect data={data} value={cycle} onChange={pick} />}
      {empty}
      {data && rows.length > 0 && <Histogram prices={rows.map((r) => r.price)} label={label} />}
    </Disclosure>
  )
  const list = (
    <Disclosure
      id="sale-prices"
      title="Every sale price"
      meta={meta}
      defaultOpen={volume !== "high"}
      onOpenChange={setListOpen}
      testId="item-prices"
    >
      {waiting}
      {data && <Skipped data={data} />}
      {data && data.groups.length > 1 && (
        <p className="section-sub" data-testid="item-price-note">
          Each cycle has its own currencies, none converted.
        </p>
      )}
      {data && <CycleSelect data={data} value={cycle} onChange={pick} />}
      {empty}
      {data && rows.length > 0 && (
        <>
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
    </Disclosure>
  )

  // Low volume leads with the numbers themselves, high volume with their spread.
  return volume === "low" ? (
    <>
      {list}
      {spread}
    </>
  ) : (
    <>
      {spread}
      {list}
    </>
  )
}

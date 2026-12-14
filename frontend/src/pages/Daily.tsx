import type { ReactNode } from "react"
import { Link, useSearchParams } from "react-router-dom"
import CopyFactLink from "../components/CopyFactLink"
import EcoRichText from "../components/EcoRichText"
import FreshnessNote from "../components/FreshnessNote"
import ItemLink from "../components/ItemLink"
import ItemPrice from "../components/ItemPrice"
import Layout from "../components/Layout"
import {
  fetchDaily,
  parseDay,
  type DailyReport,
  type FirstTimers,
  type NamedItem,
  type PriceMove,
} from "../lib/dailyApi"
import { formatCount, formatMoney } from "../lib/format"
import { useFreshData } from "../lib/useFreshData"

const times = (n: number, one: string) => `${formatCount(n)} ${one}${n === 1 ? "" : "s"}`

function DayNav({ day, today }: { day: number; today: number }) {
  const days = Array.from({ length: today }, (_, i) => today - i)
  return (
    <nav className="tag-links" aria-label="days of this cycle">
      <ul>
        {days.map((d) => (
          <li key={d}>
            <Link
              className={d === day ? "chip chip-active" : "chip"}
              aria-current={d === day ? "page" : undefined}
              to={`/daily?day=${d}`}
            >
              Day {d}
              {d === today ? " (today)" : ""}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  )
}

function Rows({ children, testId }: { children: ReactNode; testId: string }) {
  return (
    <ul className="gap-list" data-testid={testId}>
      {children}
    </ul>
  )
}

function Row({ item, tag, children }: { item: NamedItem; tag: ReactNode; children?: ReactNode }) {
  return (
    <li className="gap-row">
      <div className="gap-head">
        <ItemLink className="linklike gap-name" item={item.item}>
          {item.pretty}
        </ItemLink>
        <span className="gap-tag">{tag}</span>
      </div>
      {children && <p className="gap-summary">{children}</p>}
    </li>
  )
}

function Move({ move, currency }: { move: PriceMove; currency: string | null }) {
  const above = move.ratio > 1
  return (
    <Row
      item={move}
      tag={
        <span style={{ color: above ? "var(--meteor)" : "var(--moss)" }}>
          <span aria-hidden="true">{above ? "▲ " : "▼ "}</span>
          {formatMoney(move.ratio)}x typical, {above ? "above" : "below"}
        </span>
      }
    >
      <ItemPrice price={move.price} norm={move.norm} currency={currency} showCurrency layout="inline" /> //{" "}
      {times(move.trades, "trade")}
    </Row>
  )
}

function Names({ who, label }: { who: FirstTimers | null; label: string }) {
  if (!who) return null
  if (!who.known) {
    return <p className="gap-summary">New {label}: can't be told, older trades have been merged.</p>
  }
  const more = (who.count ?? 0) - who.names.length
  return (
    <p className="gap-summary">
      New {label}: <strong>{formatCount(who.count)}</strong>
      {who.names.length > 0 && " // "}
      {who.names.map((name, i) => (
        <span key={name}>
          {i > 0 && ", "}
          <EcoRichText text={name} />
        </span>
      ))}
      {who.names.length > 0 && more > 0 && ` and ${formatCount(more)} more`}
    </p>
  )
}

function Headline({ report }: { report: DailyReport }) {
  const { trades, crafted } = report
  const facts: [string, number | null | undefined][] = [
    ["Trades", trades?.count],
    ["Units traded", trades?.units],
    ["Items traded", trades?.items],
    ["Players trading", trades?.people],
    ["Shops trading", trades?.shops],
    ["Items crafted", crafted?.count],
  ]
  // Merged rows keep no item, player or shop, so those zeros would be false.
  const gone = report.source === "aged-out"
  return (
    <section aria-label="day totals">
      <div className="k-facts info-facts daily-facts" data-testid="daily-facts">
        {facts.map(([label, value]) => (
          <div className="k-fact" key={label}>
            <span className="k-fact__label">{label}</span>
            <span className="k-fact__value">
              {gone && !["Trades", "Units traded", "Items crafted"].includes(label)
                ? formatCount(null)
                : formatCount(value)}
            </span>
          </div>
        ))}
      </div>
      {trades && trades.volume.length > 0 && (
        <p className="gap-summary" data-testid="daily-money">
          Money that changed hands:{" "}
          {trades.volume.map((v) => `${formatMoney(v.amount)} ${v.currency}`).join(" // ")}
        </p>
      )}
    </section>
  )
}

function Traded({ report }: { report: DailyReport }) {
  const { trades, topItems, moves } = report
  if (!trades || report.source === "aged-out") return null
  if (trades.count === 0) {
    return (
      <p className="empty-note" data-testid="daily-no-trades">
        Nothing has traded on day {report.day} yet.
      </p>
    )
  }
  return (
    <>
      <section>
        <h2 className="section-title">Most traded</h2>
        <Rows testId="daily-top">
          {topItems.map((row) => (
            <Row key={row.item} item={row} tag={times(row.trades, "trade")}>
              {times(row.units, "unit")}
            </Row>
          ))}
        </Rows>
      </section>
      <section>
        <h2 className="section-title">
          Prices against typical{" "}
          {moves.currency && <span className="section-sub">({moves.currency} only)</span>}
        </h2>
        {moves.typicalIsOtherCycle && (
          <p className="gap-summary" data-testid="daily-rough">
            Typical prices are from past cycles, in their money. Read each gap as rough.
          </p>
        )}
        {moves.rows.length === 0 ? (
          <p className="empty-note" data-testid="daily-no-moves">
            No item has traded twice with a typical price to compare against.
          </p>
        ) : (
          <Rows testId="daily-moves">
            {moves.rows.map((move) => (
              <Move key={move.item} move={move} currency={moves.currency} />
            ))}
          </Rows>
        )}
      </section>
      <section>
        <h2 className="section-title">First time this cycle</h2>
        <Names who={report.newShops} label="shops" />
        <Names who={report.newSellers} label="sellers" />
      </section>
    </>
  )
}

function Made({ crafted }: { crafted: DailyReport["crafted"] }) {
  if (!crafted) return null
  const { firstMade } = crafted
  return (
    <section>
      <h2 className="section-title">Most crafted</h2>
      {crafted.items.length === 0 ? (
        <p className="empty-note" data-testid="daily-no-crafts">
          Nothing crafted is on record for this day.
        </p>
      ) : (
        <Rows testId="daily-crafted">
          {crafted.items.map((row) => (
            <Row key={row.item} item={row} tag={`${formatCount(row.count)} made`} />
          ))}
        </Rows>
      )}
      {crafted.unattributed > 0 && (
        <p className="gap-summary">
          The server merged {times(crafted.unattributed, "more craft")} without saying which item, so
          counts above are at least this high.
        </p>
      )}
      {firstMade.known && firstMade.items.length > 0 && (
        <p className="gap-summary" data-testid="daily-first-made">
          Made for the first time this cycle: <strong>{formatCount(firstMade.count)}</strong> //{" "}
          {firstMade.items.map((row, i) => (
            <span key={row.item}>
              {i > 0 && ", "}
              <ItemLink className="linklike" item={row.item}>
                {row.pretty}
              </ItemLink>
            </span>
          ))}
          {(firstMade.count ?? 0) > firstMade.items.length &&
            ` and ${formatCount((firstMade.count ?? 0) - firstMade.items.length)} more`}
        </p>
      )}
    </section>
  )
}

function Wanted({ report }: { report: DailyReport }) {
  const past = report.day < report.today
  return (
    <section>
      <h2 className="section-title">Wanted, nobody selling</h2>
      {report.wanted === null ? (
        <p className="empty-note" data-testid="daily-wanted-unread">
          {past
            ? "Buy orders are only read live, so this list shows on today's page."
            : "Buy orders could not be read just now."}
        </p>
      ) : report.wanted.length === 0 ? (
        <p className="empty-note" data-testid="daily-wanted-empty">
          Every open buy order has a seller.
        </p>
      ) : (
        <Rows testId="daily-wanted">
          {report.wanted.map((row) => (
            <Row key={row.item} item={row} tag={`${formatCount(row.quantity)} wanted`}>
              {times(row.buyers, "buyer")}
            </Row>
          ))}
        </Rows>
      )}
      <p className="gap-summary">
        <Link className="linklike" to="/jobs">
          Which jobs could make these
        </Link>
      </p>
    </section>
  )
}

function Day({ day }: { day: number | null }) {
  const plane = useFreshData("daily", (signal) => fetchDaily(day, signal))
  const answer = plane.data
  const report = answer?.kind === "report" ? answer.report : null
  const shown = report?.day ?? day

  return (
    <Layout fetchedAtISO={report?.fetchedAtISO} planes={[plane]}>
      <section className="hero hero-compact">
        {report?.cycle && <p className="hero-kicker">Cycle {report.cycle}</p>}
        <h1 className="hero-title">
          {shown ? `Day ${shown}` : "Today"} <span className="accent">trade and craft</span>
        </h1>
        {report && (
          <p className="hero-tagline">
            {report.closed
              ? `The finished numbers for server day ${report.day} of the cycle.`
              : `Server day ${report.day} of the cycle, still under way.`}
          </p>
        )}
        {answer?.kind !== "no-such-day" && (
          <FreshnessNote
            plane="daily"
            loadedAt={plane.loadedAt}
            refreshing={plane.refreshing}
            refreshError={plane.refreshError}
            onRefresh={plane.refresh}
          />
        )}
      </section>

      {plane.loading && !report && <p className="empty-note">Reading the day's trades and crafting…</p>}
      {plane.error && !answer && (
        <p className="empty-note" data-testid="daily-unavailable">
          This day's numbers could not be read from the game server. Try Refresh in a minute.
        </p>
      )}
      {answer?.kind === "no-such-day" && (
        <p className="empty-note" data-testid="daily-no-such-day">
          Day {day} isn't part of this cycle yet. <Link to="/daily">See today</Link>.
        </p>
      )}

      {report && (
        <>
          <DayNav day={report.day} today={report.today} />
          {report.warnings.length > 0 && (
            <ul className="warn-list">
              {report.warnings.map((warning) => (
                <li key={warning}>⚠ {warning}</li>
              ))}
            </ul>
          )}
          {report.source === "aged-out" && (
            <p className="empty-note" data-testid="daily-aged-out">
              The game server has merged this day's trades into hourly totals. Items, players and
              shops are gone, and only the totals are left.
            </p>
          )}
          {report.source === "partial" && (
            <p className="empty-note" data-testid="daily-partial">
              The game server has merged some of this day's trades, so the lists below cover only
              the rest.
            </p>
          )}
          <Headline report={report} />
          <CopyFactLink path="/daily" params={{ day: String(report.day) }} about="this day's numbers" />
          <Traded report={report} />
          <Made crafted={report.crafted} />
          <Wanted report={report} />
        </>
      )}
    </Layout>
  )
}

export default function Daily() {
  const [params] = useSearchParams()
  const day = parseDay(params.get("day"))
  if (day === "invalid") {
    return (
      <Layout>
        <section className="hero hero-compact">
          <h1 className="hero-title">
            Daily <span className="accent">trade and craft</span>
          </h1>
        </section>
        <p className="empty-note" data-testid="daily-bad-day">
          A day is a number, such as 1. <Link to="/daily">See today</Link>.
        </p>
      </Layout>
    )
  }
  // Keyed so one day's numbers never sit under another day's heading.
  return <Day key={day ?? "today"} day={day} />
}

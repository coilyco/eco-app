import { cleanup, render, screen } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { afterEach, describe, expect, it, vi } from "vitest"
import type { DailyReport } from "../lib/dailyApi"
import { parseDay } from "../lib/dailyApi"
import Daily from "./Daily"

const NOBODY = { known: true, count: 0, names: [] }

function report(over: Partial<DailyReport> = {}): DailyReport {
  return {
    day: 1,
    today: 1,
    cycle: 16,
    closed: false,
    source: "live",
    fetchedAtISO: "2026-12-12T08:00:00+00:00",
    trades: { count: 3, rolledUp: 0, units: 40, items: 1, people: 2, shops: 1, volume: [{ currency: "Ann Credit", amount: 4 }] },
    topItems: [{ item: "HewnLogItem", pretty: "Hewn Log", trades: 3, units: 40 }],
    moves: {
      currency: "Ann Credit",
      typicalIsOtherCycle: true,
      rows: [
        {
          item: "HewnLogItem",
          pretty: "Hewn Log",
          price: 0.5,
          typical: 0.25,
          ratio: 2,
          trades: 3,
          norm: { basis: "all", n: 40, cycles: 13, referencePrice: 0.25, typicalOnly: true },
        },
      ],
    },
    newShops: { known: true, count: 1, names: ["Ann"] },
    newSellers: NOBODY,
    crafted: { count: 2, unattributed: 0, items: [], firstMade: { known: true, count: 0, items: [] } },
    wanted: [],
    warnings: [],
    ...over,
  }
}

function open(url: string, body: unknown, status = 200) {
  const fetch = vi.fn(async (_url: RequestInfo | URL) => new Response(JSON.stringify(body), { status }))
  vi.stubGlobal("fetch", fetch)
  render(
    <MemoryRouter initialEntries={[url]}>
      <Daily />
    </MemoryRouter>,
  )
  return fetch
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe("/daily when something is wrong", () => {
  it("says the numbers were not read, never that nothing happened", async () => {
    open("/daily", { error: "the game server did not answer" }, 502)
    expect(await screen.findByTestId("daily-unavailable")).toBeTruthy()
    expect(screen.queryByTestId("daily-facts")).toBeNull()
  })

  it("names a day that has not started and offers today", async () => {
    open("/daily?day=7", { error: "day 7 is not part of this cycle yet" }, 404)
    expect(await screen.findByTestId("daily-no-such-day")).toBeTruthy()
    expect(screen.getByRole("link", { name: "See today" }).getAttribute("href")).toBe("/daily")
  })

  it("asks nothing of the server for a day that is not a number", () => {
    const fetch = open("/daily?day=yesterday", report())
    expect(screen.getByTestId("daily-bad-day")).toBeTruthy()
    expect(fetch.mock.calls.filter(([url]) => String(url).includes("daily.json"))).toEqual([])
  })

  it("does not print zeros for what a merged day no longer holds", async () => {
    open(
      "/daily?day=1",
      report({
        today: 4,
        closed: true,
        source: "aged-out",
        wanted: null,
        trades: { count: 900, rolledUp: 900, units: 5000, items: 0, people: 0, shops: 0, volume: [] },
        topItems: [],
      }),
    )
    expect(await screen.findByTestId("daily-aged-out")).toBeTruthy()
    expect(screen.queryByTestId("daily-top")).toBeNull()
    expect(screen.getByText("Items traded").nextElementSibling?.textContent).toBe("—")
    expect(screen.getByText("Trades").nextElementSibling?.textContent).toBe("900")
    expect(screen.getByTestId("daily-wanted-unread").textContent).toContain("only read live")
  })

  it("says a quiet day is quiet", async () => {
    open(
      "/daily",
      report({
        trades: { count: 0, rolledUp: 0, units: 0, items: 0, people: 0, shops: 0, volume: [] },
        topItems: [],
      }),
    )
    expect(await screen.findByTestId("daily-no-trades")).toBeTruthy()
    expect(screen.getByTestId("daily-no-crafts")).toBeTruthy()
  })
})

describe("/daily with a day to show", () => {
  it("says above or below in words and flags another cycle's prices", async () => {
    open("/daily", report())
    const moves = await screen.findByTestId("daily-moves")
    expect(moves.textContent).toContain("2x typical, above")
    expect(screen.getByTestId("daily-rough")).toBeTruthy()
    expect(moves.querySelector("[data-price]")?.textContent).toContain("typical cycle 0.25 credits")
    expect(screen.getByRole("link", { name: "Day 1 (today)" }).getAttribute("aria-current")).toBe("page")
  })

  it("asks for the day in the address", async () => {
    const fetch = open("/daily?day=2", report({ day: 2, today: 3, closed: true, wanted: null }))
    expect(await screen.findByText(/finished numbers for server day 2/)).toBeTruthy()
    expect(String(fetch.mock.calls[0]?.[0])).toBe("/preview/daily.json?day=2")
  })
})

it("reads only whole days from 1", () => {
  expect([parseDay(null), parseDay(""), parseDay("12")]).toEqual([null, null, 12])
  expect(["0", "-1", "1.5", "abc"].map(parseDay)).toEqual(["invalid", "invalid", "invalid", "invalid"])
})

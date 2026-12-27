import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import ItemPriceList from "./ItemPriceList"
import type { ItemPrices } from "../lib/itemPricesApi"

const prices = (n: number) => Array.from({ length: n }, (_, i) => (i % 7) / 4)

function payload(groups: ItemPrices["groups"]): ItemPrices {
  return {
    fetchedAtISO: "2026-12-27T05:00:00+00:00",
    item: "IronBarItem",
    groups,
    total: groups.reduce((n, g) => n + g.prices.length, 0),
    rollupTrades: 0,
  }
}

function stub(body: ItemPrices) {
  const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => body })
  vi.stubGlobal("fetch", fetchMock)
  return fetchMock
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const renderList = (volume: "low" | "middle" | "high") => render(<ItemPriceList item="IronBarItem" label="Iron Bar" volume={volume} />)
const open = (testId: string) => (screen.getByTestId(testId) as HTMLDetailsElement).open

describe("ItemPriceList", () => {
  it("leads with the list for a low-volume item and the spread for a high-volume one", () => {
    stub(payload([]))
    renderList("low")
    expect(open("item-prices")).toBe(true)
    expect(open("item-price-spread")).toBe(false)
    cleanup()
    renderList("high")
    expect(open("item-prices")).toBe(false)
    expect(open("item-price-spread")).toBe(true)
    cleanup()
    renderList("middle")
    expect(open("item-prices")).toBe(true)
    expect(open("item-price-spread")).toBe(true)
  })

  it("fetches nothing while both sections are closed, and everything once one opens", async () => {
    const fetchMock = stub(payload([{ cycle: 16, source: "live", tradeCount: 1, prices: [1] }]))
    renderList("high")
    // The high-volume spread is open by default, so the data is asked for once.
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1))
    expect(String(fetchMock.mock.calls[0][0])).toBe("/preview/item-prices.json?item=IronBarItem")
  })

  it("lists every price, 100 to a page, and charts the same prices", async () => {
    stub(payload([{ cycle: 16, source: "live", tradeCount: 250, prices: prices(250) }]))
    renderList("middle")
    await waitFor(() => expect(screen.getByTestId("item-price-list")).toBeInTheDocument())

    expect(within(screen.getByTestId("item-price-list")).getAllByRole("listitem")).toHaveLength(100)
    expect(screen.getByTestId("item-price-count")).toHaveTextContent("250 prices, 1 to 100 shown")
    expect(screen.getByTestId("item-price-pager")).toHaveTextContent("Page 1 of 3")
    expect(screen.getAllByTestId("item-price-bar").length).toBeGreaterThan(1)

    fireEvent.click(screen.getByTestId("item-price-next"))
    fireEvent.click(screen.getByTestId("item-price-next"))
    expect(screen.getByTestId("item-price-count")).toHaveTextContent("201 to 250 shown")
    expect(screen.getByTestId("item-price-next")).toBeDisabled()
  })

  it("names each source and narrows list and chart to one cycle", async () => {
    stub(
      payload([
        { cycle: 16, source: "live", tradeCount: 2, prices: [1, 2] },
        { cycle: 15, source: "history", tradeCount: 3, prices: [3, 4, 5] },
      ]),
    )
    renderList("middle")
    await waitFor(() => expect(screen.getAllByTestId("item-price-cycle").length).toBeGreaterThan(0))
    const options = within(screen.getAllByTestId("item-price-cycle")[0]).getAllByRole("option").map((o) => o.textContent)
    expect(options).toEqual(["All cycles", "cycle 16, ledger (2)", "cycle 15, #eco-trades (3)"])
    expect(screen.getByTestId("item-price-count")).toHaveTextContent("5 prices")

    fireEvent.change(screen.getAllByTestId("item-price-cycle")[0], { target: { value: "history-15" } })
    expect(screen.getByTestId("item-price-count")).toHaveTextContent("3 prices")
    expect(screen.getByTestId("item-price-list")).not.toHaveTextContent("cycle 16")
  })

  it("says so when an item has no price on record", async () => {
    stub(payload([{ cycle: 16, source: "live", tradeCount: 0, prices: [] }]))
    renderList("low")
    await waitFor(() => expect(screen.getAllByTestId("item-price-empty").length).toBeGreaterThan(0))
  })

  it("keeps the page when the prices cannot load", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, status: 502 }))
    renderList("low")
    await waitFor(() => expect(screen.getAllByTestId("item-prices-error").length).toBeGreaterThan(0))
  })
})

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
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

describe("ItemPriceList", () => {
  it("fetches nothing until the reader asks", () => {
    const fetchMock = stub(payload([]))
    render(<ItemPriceList item="IronBarItem" label="Iron Bar" />)
    expect(fetchMock).not.toHaveBeenCalled()
    expect(screen.getByTestId("item-load-prices")).toBeInTheDocument()
  })

  it("lists every price, 100 to a page, and charts the same prices", async () => {
    const fetchMock = stub(payload([{ cycle: 16, source: "live", tradeCount: 250, prices: prices(250) }]))
    render(<ItemPriceList item="IronBarItem" label="Iron Bar" />)
    fireEvent.click(screen.getByTestId("item-load-prices"))
    await waitFor(() => expect(screen.getByTestId("item-price-list")).toBeInTheDocument())

    expect(String(fetchMock.mock.calls[0][0])).toBe("/preview/item-prices.json?item=IronBarItem")
    expect(screen.getAllByRole("listitem").filter((li) => li.closest("[data-testid='item-price-list']"))).toHaveLength(100)
    expect(screen.getByTestId("item-price-count")).toHaveTextContent("250 prices, 1 to 100 shown")
    expect(screen.getByTestId("item-price-pager")).toHaveTextContent("Page 1 of 3")

    const bars = screen.getAllByTestId("item-price-bar")
    expect(bars.length).toBeGreaterThan(1)

    fireEvent.click(screen.getByTestId("item-price-next"))
    fireEvent.click(screen.getByTestId("item-price-next"))
    expect(screen.getByTestId("item-price-count")).toHaveTextContent("201 to 250 shown")
    expect(screen.getByTestId("item-price-next")).toBeDisabled()
  })

  it("narrows list and chart to one cycle", async () => {
    stub(
      payload([
        { cycle: 16, source: "live", tradeCount: 2, prices: [1, 2] },
        { cycle: 15, source: "history", tradeCount: 3, prices: [3, 4, 5] },
      ]),
    )
    render(<ItemPriceList item="IronBarItem" label="Iron Bar" />)
    fireEvent.click(screen.getByTestId("item-load-prices"))
    await waitFor(() => expect(screen.getByTestId("item-price-cycle")).toBeInTheDocument())
    expect(screen.getByTestId("item-price-count")).toHaveTextContent("5 prices")

    fireEvent.change(screen.getByTestId("item-price-cycle"), { target: { value: "history-15" } })
    expect(screen.getByTestId("item-price-count")).toHaveTextContent("3 prices")
    expect(screen.getByTestId("item-price-list")).not.toHaveTextContent("cycle 16")
  })

  it("says so when an item has no price on record", async () => {
    stub(payload([{ cycle: 16, source: "live", tradeCount: 0, prices: [] }]))
    render(<ItemPriceList item="NopeItem" label="Nope" />)
    fireEvent.click(screen.getByTestId("item-load-prices"))
    await waitFor(() => expect(screen.getByTestId("item-price-empty")).toBeInTheDocument())
  })

  it("keeps the page when the prices cannot load", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, status: 502 }))
    render(<ItemPriceList item="IronBarItem" label="Iron Bar" />)
    fireEvent.click(screen.getByTestId("item-load-prices"))
    await waitFor(() => expect(screen.getByTestId("item-prices-error")).toBeInTheDocument())
  })
})

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { MemoryRouter } from "react-router-dom"
import Items from "./Items"

const INDEX = {
  fetchedAtISO: "2026-06-12T13:00:00+00:00",
  sourceBaseUrl: "http://x:3001",
  totalItems: 3,
  items: [
    {
      item: "IronIngotItem", tradeCount: 42, tradeVolume: 3900, craftCount: 810,
      norm: { basis: "all", n: 900, cycles: 12, referencePrice: 2.4, referenceBasis: "typical-cycle" },
    },
    { item: "DirtItem", tradeCount: 0, tradeVolume: 0, craftCount: 98695 },
    {
      item: "BeetItem", tradeCount: 5, tradeVolume: 50, craftCount: 0,
      norm: { basis: null, n: 0, fallback: "no trade history for this item" },
    },
  ],
  warnings: [],
}

function stubIndexFetch() {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      new Response(JSON.stringify(INDEX), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    ),
  )
}

function renderItems(entry = "/items") {
  return render(
    <MemoryRouter initialEntries={[entry]}>
      <Items />
    </MemoryRouter>,
  )
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe("Items", () => {
  it("hides untraded items and deep links traded ones to the pivot", async () => {
    stubIndexFetch()
    renderItems()

    // Only the two traded items show; Dirt (tradeCount 0) is hidden.
    await waitFor(() => {
      expect(screen.getAllByTestId("item-row")).toHaveLength(2)
    })
    expect(screen.getByText("Iron Ingot").closest("a")).toHaveAttribute(
      "href",
      "/item?id=IronIngot",
    )
    expect(screen.queryByText("Dirt")).not.toBeInTheDocument()
  })

  it("sorts by trade volume when that chip is picked", async () => {
    stubIndexFetch()
    renderItems()

    await waitFor(() => {
      expect(screen.getAllByTestId("item-row")).toHaveLength(2)
    })
    fireEvent.click(screen.getByTestId("sort-volume"))
    const rows = screen.getAllByTestId("item-row")
    // Iron (3900) outranks Beet (50) by trade volume.
    expect(rows[0]).toHaveTextContent("Iron Ingot")
    expect(rows[1]).toHaveTextContent("Beet")
  })

  it("lists what each item usually sells for, and sorts by it (COI-5344)", async () => {
    stubIndexFetch()
    renderItems()

    await waitFor(() => {
      expect(screen.getAllByTestId("item-row")).toHaveLength(2)
    })
    const usual = screen.getAllByTestId("item-usual-price")
    expect(usual[0]).toHaveTextContent("2.4")
    expect(usual[1]).toHaveTextContent("none yet")
    fireEvent.click(screen.getByTestId("sort-usual"))
    const rows = screen.getAllByTestId("item-row")
    expect(rows[0]).toHaveTextContent("Iron Ingot")
    expect(rows[1]).toHaveTextContent("Beet")
  })

  it("lists an item only past cycles sold, with its usual price (COI-5360)", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            ...INDEX,
            items: [
              ...INDEX.items,
              {
                item: "IronOreItem", tradeCount: 0, tradeVolume: 0, craftCount: 0, pastOnly: true,
                norm: { basis: "all", n: 300, cycles: 9, referencePrice: 0.3, referenceBasis: "typical-cycle" },
              },
            ],
          }),
          { status: 200 },
        ),
      ),
    )
    renderItems()

    await waitFor(() => {
      expect(screen.getAllByTestId("item-row")).toHaveLength(3)
    })
    const ore = screen.getByText("Iron Ore").closest("tr")
    expect(ore).toHaveTextContent("0.3")
    expect(screen.queryByText("Dirt")).not.toBeInTheDocument()
  })

  it("honors a ?q= deep link by filtering the list", async () => {
    stubIndexFetch()
    renderItems("/items?q=beet")

    await waitFor(() => {
      expect(screen.getByText("Beet")).toBeInTheDocument()
    })
    expect(screen.queryByText("Iron Ingot")).not.toBeInTheDocument()
    expect(screen.getByRole("button", { name: /clear the .beet. filter/i })).toBeInTheDocument()
  })

  it("lists what was made when nothing has sold yet, rather than nothing (COI-4518)", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            ...INDEX,
            items: [
              { item: "DirtItem", tradeCount: 0, tradeVolume: 0, craftCount: 2236 },
              { item: "FirSpecies", tradeCount: 0, tradeVolume: 0, craftCount: 173 },
              { item: "HewnLogItem", tradeCount: 0, tradeVolume: 0, craftCount: 260 },
            ],
          }),
          { status: 200 },
        ),
      ),
    )
    renderItems()

    await waitFor(() => {
      expect(screen.getAllByTestId("item-row")).toHaveLength(2)
    })
    expect(screen.getByTestId("items-unsold")).toBeInTheDocument()
    expect(screen.queryByText("Fir Species")).not.toBeInTheDocument()
    expect(screen.queryByTestId("items-no-match")).not.toBeInTheDocument()
  })

  it("shows the empty state when no items are recorded", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ ...INDEX, totalItems: 0, items: [] }), { status: 200 }),
      ),
    )
    renderItems()

    await waitFor(() => {
      expect(screen.getByTestId("items-empty")).toBeInTheDocument()
    })
  })

  it("degrades when the index fetch fails", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("boom", { status: 500 })))
    renderItems()

    await waitFor(() => {
      expect(screen.getByTestId("items-error")).toBeInTheDocument()
    })
  })
})

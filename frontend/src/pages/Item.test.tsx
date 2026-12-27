import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom"
import Item from "./Item"
import { resetCatalog } from "../lib/itemLookup"

// A pivot with a compressed feed: a trade (newest), a 3-run craft, and a single
// craft by a second citizen. worldClockS ages events against real "now".
const PIVOT = {
  fetchedAtISO: "2026-06-12T13:00:00+00:00",
  sourceBaseUrl: "http://x:3001",
  item: "MortarItem",
  // 20 to 49 sales a cycle is the middle class, which shows both ends of the page.
  typicalCycleSales: 30,
  trades: [],
  crafts: [],
  feed: [
    {
      kind: "trade",
      time: 305000,
      day: 3.53,
      actor: "coilysiren",
      actionType: "CurrencyTrade",
      station: "StoreItem",
      quantity: 2,
      buyer: "rei",
      seller: "coilysiren",
      currency: "Credit",
      unitPrice: 10,
      currencyAmount: 20,
      runCount: 1,
      spanSeconds: 0,
    },
    {
      kind: "craft",
      time: 300000,
      day: 3.47,
      actor: "Reihtnog",
      actionType: "ItemCraftedAction",
      station: "MasonryTableItem",
      quantity: 4,
      buyer: "",
      seller: "",
      currency: "",
      unitPrice: null,
      currencyAmount: 0,
      runCount: 3,
      spanSeconds: 1800,
    },
    {
      kind: "craft",
      time: 100000,
      day: 1.16,
      actor: "tarnbright",
      actionType: "ItemCraftedAction",
      station: "(hand)",
      quantity: 1,
      buyer: "",
      seller: "",
      currency: "",
      unitPrice: null,
      currencyAmount: 0,
      runCount: 1,
      spanSeconds: 0,
    },
  ],
  feedTruncated: false,
  summary: {
    crafters: [
      { name: "Reihtnog", quantity: 12, events: 3 },
      { name: "tarnbright", quantity: 1, events: 1 },
    ],
    supply: {
      storeCount: 1,
      totalQuantity: 8,
      offers: [
        { store: "coilysiren's Store", owner: "coilysiren", price: 10, quantity: 8, currency: "Credit", source: "history" },
      ],
      capped: false,
    },
    demand: {
      storeCount: 1,
      totalQuantity: 5,
      offers: [
        { store: "rei's Stall", owner: "rei", price: 9, quantity: 5, currency: "Credit", source: "history" },
      ],
      capped: false,
    },
    live: false,
  },
  worldClockS: 310000,
  tradeCount: 1,
  tradeVolume: 20,
  craftCount: 4,
  craftQuantity: 13,
  warnings: [],
}

const component = (item: string, displayName: string, quantity = 1, isTag = false) => ({
  item,
  displayName,
  quantity,
  isTag,
})
const recipe = <T extends Record<string, unknown>>(over: T) => ({
  ingredients: [],
  byproducts: [],
  station: "",
  stationDisplayName: "",
  skill: null,
  laborCost: 0,
  craftMinutes: 1,
  tableTierRequired: null,
  variants: [],
  family: "",
  isDefault: false,
  isBlueprint: false,
  ...over,
})

// Mortar is made two ways (the main recipe listed first) and goes into a wall.
const INDEX = {
  fetchedAtISO: "2026-06-12T13:00:00+00:00",
  source: "test",
  version: 1,
  counts: { recipes: 3, skills: 0, tags: 0, products: 2, stations: 2 },
  recipes: [
    recipe({
      name: "BakedMortar",
      displayName: "Baked Mortar",
      product: component("MortarItem", "Mortar", 3),
      ingredients: [component("SandItem", "Sand", 2)],
      station: "KilnObject",
    }),
    recipe({
      name: "Mortar",
      displayName: "Mortar",
      product: component("MortarItem", "Mortar", 1),
      ingredients: [component("SandItem", "Sand", 1)],
      station: "MasonryTableObject",
      isDefault: true,
    }),
    recipe({
      name: "StoneWall",
      displayName: "Stone Wall",
      product: component("StoneWallItem", "Stone Wall"),
      ingredients: [component("MortarItem", "Mortar", 2)],
      station: "MasonryTableObject",
      isDefault: true,
    }),
  ],
  byProduct: { MortarItem: ["BakedMortar", "Mortar"], StoneWallItem: ["StoneWall"] },
  bySkill: {},
  byStation: {},
  skills: [],
  tags: { Binder: ["MortarItem", "SandItem"] },
  warnings: [],
}

// The page loads the item's own recipes (the service's ?product= filter), its
// market pivot, and on request the whole recipe graph.
function answer(url: string, payload: unknown) {
  const u = new URL(url, "http://x")
  if (u.pathname.endsWith("item-prices.json")) return { item: "MortarItem", fetchedAtISO: "", groups: [], total: 0, rollupTrades: 0 }
  if (!u.pathname.endsWith("recipes.json")) return payload
  const product = u.searchParams.get("product")
  if (!product) return INDEX
  const recipes = INDEX.recipes.filter((r) => [product, `${product}Item`].includes(r.product.item))
  return { ...INDEX, recipes }
}

function stubPivotFetch(payload: unknown = PIVOT) {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockImplementation(async (url: string) =>
      new Response(JSON.stringify(answer(String(url), payload)), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    ),
  )
}

function Where() {
  const loc = useLocation()
  return <p data-testid="where">{`${loc.pathname}${loc.search}${loc.hash}`}</p>
}

function renderItem(entry = "/item?id=Mortar") {
  return render(
    <MemoryRouter initialEntries={[entry]}>
      <Routes>
        <Route
          path="/item"
          element={
            <>
              <Item />
              <Where />
            </>
          }
        />
      </Routes>
    </MemoryRouter>,
  )
}

afterEach(() => {
  cleanup()
  resetCatalog()
  vi.restoreAllMocks()
})

describe("Item", () => {
  it("links the item's tags", async () => {
    stubPivotFetch()
    renderItem()
    const link = await screen.findByRole("link", { name: "Binder" })
    expect(link).toHaveAttribute("href", "/tag?id=Binder")
  })

  it("rewrites a mistyped id to the game's spelling, keeping the rest of the URL", async () => {
    stubPivotFetch()
    renderItem("/item?id=mortar&show=price")
    await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("/item?id=Mortar&show=price"))
  })

  it("renders the summary, the merged feed, and compressed relative-time rows", async () => {
    stubPivotFetch()
    renderItem()

    await waitFor(() => {
      expect(screen.getByTestId("item-pill")).toHaveTextContent("1 trades · 13 made")
    })
    expect(screen.getByTestId("item-crafters")).toHaveTextContent("Reihtnog")
    expect(screen.getByTestId("item-supply")).toHaveTextContent("coilysiren's Store")
    expect(screen.getByTestId("item-demand")).toHaveTextContent("rei")

    const rows = screen.getAllByTestId("item-feed-row")
    expect(rows).toHaveLength(3)
    expect(rows[0]).toHaveTextContent("coilysiren sold 2 Mortar to rei @ 10 Credit")
    expect(rows[1]).toHaveTextContent("Reihtnog crafted 4 Mortar at Masonry Table")
    expect(rows[1]).toHaveTextContent("3 crafts over 30 minutes")
    expect(screen.getByTestId("back-to-items")).toHaveAttribute("href", "/items")
  })

  it("suggests an ask and a bid from sales in several credits, and says how", async () => {
    // HewnLog on 2026-10-12: six stores, six personal credits, 1,130 past sales in none of them.
    const sale = (unitPrice: number, currency: string, n: number) =>
      Array.from({ length: n }, () => ({ unitPrice, currency, quantity: 1, eventCount: 1, direction: "buy" }))
    const trades = [
      ...sale(0.14, "Zynx Credit", 6),
      ...sale(0.3, "Upgrade Credit", 4),
      ...sale(0.29, "Ice Dragon Credit", 3),
      ...sale(0.3, "reihtnog Credit", 3),
      ...sale(0.4, "Cookie Credit", 3),
      ...sale(0.4, "tarnbright Credit", 1),
    ]
    const norm = { basis: "all", n: 1130, cycles: 13, referenceCurrency: "Sirens Credit" }
    stubPivotFetch({ ...PIVOT, trades, tradeCount: 20, norm })
    renderItem()

    const ask = await screen.findByTestId("item-suggestion-ask")
    expect(ask).toHaveTextContent("0.3 per unit")
    expect(screen.getByTestId("item-suggestion-bid")).toHaveTextContent("0.14 per unit")
    expect(screen.getByTestId("item-suggestion-basis")).toHaveTextContent("20, 0.14 to 0.4 each")
    expect(screen.getByTestId("item-suggestion-credits")).toHaveTextContent("6")
    expect(screen.queryByTestId("item-suggestion-few")).toBeNull()
    expect(screen.queryByTestId("item-suggestion-empty")).toBeNull()
  })

  it("says so when sales exist but none has a price, and shows no block with no sales", async () => {
    stubPivotFetch({ ...PIVOT, trades: [{ unitPrice: null, currency: "Barter", quantity: 1 }], tradeCount: 1 })
    renderItem()
    expect(await screen.findByTestId("item-suggestion-empty")).toHaveTextContent("No sale of Mortar has a price yet.")
    cleanup()

    stubPivotFetch({ ...PIVOT, trades: [], tradeCount: 0, craftCount: 4 })
    renderItem()
    await waitFor(() => expect(screen.getByTestId("item-pill")).toBeInTheDocument())
    expect(screen.queryByTestId("item-suggestion")).toBeNull()
  })

  it("suggests a typical past cycle's price on day 0, and says what it is relative to (COI-4517)", async () => {
    // HewnLog on cycle 16 day 0: 260 made, no sale yet, the cycle not indexed.
    const norm = {
      basis: "all", n: 1130, cycles: 13, referencePrice: 0.3, referenceBasis: "typical-cycle", indexRange: [0.72, 1.57],
    }
    stubPivotFetch({ ...PIVOT, trades: [], tradeCount: 0, craftCount: 260, norm })
    renderItem()
    expect(await screen.findByTestId("item-reference-price")).toHaveTextContent("0.3 credits per unit")
    expect(screen.getByTestId("item-reference-range")).toHaveTextContent("0.22 to 0.47 credits")
    expect(screen.getByTestId("item-reference-basis")).toHaveTextContent("1,130 over 13 cycles")
    expect(screen.getByTestId("item-reference-now")).toHaveTextContent("0")
    expect(screen.getByTestId("item-suggestion")).toHaveTextContent("Suggested price")
  })

  it("keeps the past-cycle reference beside a suggestion one sale set (COI-4517)", async () => {
    // HewnLog on cycle 16 day 0, an hour later: one sale at 0.5, more than twice the typical price.
    const norm = {
      basis: "all", n: 1130, cycles: 13, referencePrice: 0.22, referenceBasis: "typical-cycle", indexRange: [0.72, 1.57],
    }
    const trades = [{ unitPrice: 0.5, currency: "yourock17 Credit", quantity: 1, eventCount: 1, direction: "buy" }]
    stubPivotFetch({ ...PIVOT, trades, tradeCount: 1, norm })
    renderItem()
    expect(await screen.findByTestId("item-suggestion-ask")).toHaveTextContent("0.5 per unit")
    // The ask and bid rows already print the typical past price, so it is not a third row.
    expect(screen.queryByTestId("item-reference-price")).toBeNull()
    expect(screen.getByTestId("item-suggestion-list")).toHaveTextContent("typical cycle 0.22 credits")
    expect(screen.getByTestId("item-reference-range")).toHaveTextContent("0.16 to 0.35 credits")
    expect(screen.getByTestId("item-reference-now")).toHaveTextContent("1")
    cleanup()

    stubPivotFetch({ ...PIVOT, trades: Array(5).fill(trades[0]), tradeCount: 5, norm })
    renderItem()
    await screen.findByTestId("item-suggestion-ask")
    expect(screen.queryByTestId("item-reference-price")).toBeNull()
  })

  it("shows the price with no show= flag, and says when no past cycle sold the item (COI-5344)", async () => {
    const trades = [{ unitPrice: 0.5, currency: "yourock17 Credit", quantity: 1, eventCount: 1, direction: "buy" }]
    stubPivotFetch({ ...PIVOT, trades, tradeCount: 1, norm: { basis: null, n: 0, fallback: "no trade history for this item" } })
    renderItem("/item?id=Mortar")
    await screen.findByTestId("item-suggestion-ask")
    expect(screen.getByTestId("item-answer-price")).toHaveTextContent("ask 0.5 per unit")
    expect(screen.getByTestId("item-answer-price")).toHaveTextContent("no past sales yet")
    expect(screen.getByTestId("item-suggestion-ask")).toHaveTextContent("0.5 per unit")
    expect(screen.getByTestId("item-no-history")).toHaveTextContent("No past cycle sold Mortar.")
    cleanup()

    // A past price exists, so nothing claims the history is missing.
    const norm = { basis: "all", n: 1130, cycles: 13, referencePrice: 0.22, referenceBasis: "typical-cycle" }
    stubPivotFetch({ ...PIVOT, trades, tradeCount: 1, norm })
    renderItem("/item?id=Mortar")
    await screen.findByTestId("item-suggestion-ask")
    expect(screen.queryByTestId("item-no-history")).toBeNull()
  })

  it("says no past cycle sold it when nothing has sold at all (COI-5344)", async () => {
    stubPivotFetch({ ...PIVOT, trades: [], tradeCount: 0, craftCount: 4, norm: { basis: null, n: 0 } })
    renderItem("/item?id=Mortar")
    await waitFor(() =>
      expect(screen.getByTestId("item-answer-price")).toHaveTextContent("No price yet, and no past cycle sold it."),
    )
  })

  it("leads with the plain price list and drops every aggregate for a low-volume item (COI-5841)", async () => {
    const trades = [{ unitPrice: 12.5, currency: "Credit", quantity: 1, eventCount: 1, direction: "buy" }]
    stubPivotFetch({ ...PIVOT, typicalCycleSales: 2, trades, tradeCount: 1, norm: { basis: "all", n: 12, cycles: 5, referencePrice: 11 } })
    renderItem()
    await screen.findByTestId("item-prices")
    expect(screen.queryByTestId("item-suggestion")).toBeNull()
    expect((screen.getByTestId("item-prices") as HTMLDetailsElement).open).toBe(true)
    expect((screen.getByTestId("item-price-spread") as HTMLDetailsElement).open).toBe(false)
    expect(screen.getByTestId("item-answer-price")).toHaveTextContent("12.5")
    expect(screen.getByTestId("item-answer-price")).toHaveTextContent("last sale, 1 this cycle")
    expect(screen.getByTestId("item-answer-price")).not.toHaveTextContent("ask")
    expect((screen.getByTestId("item-timeline") as HTMLDetailsElement).open).toBe(true)
  })

  it("reads an item no earlier cycle sold as low volume (COI-5841)", async () => {
    stubPivotFetch({ ...PIVOT, typicalCycleSales: null })
    renderItem()
    await screen.findByTestId("item-prices")
    expect(screen.queryByTestId("item-suggestion")).toBeNull()
  })

  it("leads with the aggregates and closes the sale list for a high-volume item (COI-5841)", async () => {
    const trades = Array.from({ length: 6 }, () => ({ unitPrice: 0.6, currency: "Credit", quantity: 1, eventCount: 1, direction: "buy" }))
    stubPivotFetch({ ...PIVOT, typicalCycleSales: 60, trades, tradeCount: 6, norm: { basis: "all", n: 900, cycles: 15 } })
    renderItem()
    await screen.findByTestId("item-suggestion-ask")
    expect((screen.getByTestId("item-suggestion") as HTMLDetailsElement).open).toBe(true)
    expect((screen.getByTestId("item-price-spread") as HTMLDetailsElement).open).toBe(true)
    expect((screen.getByTestId("item-prices") as HTMLDetailsElement).open).toBe(false)
    expect((screen.getByTestId("item-timeline") as HTMLDetailsElement).open).toBe(false)
  })

  it("opens a closed section from a link into it, and a click toggles it (COI-5841)", async () => {
    stubPivotFetch({ ...PIVOT, typicalCycleSales: 60 })
    renderItem("/item?id=Mortar#how-to-make")
    await screen.findByTestId("item-recipes")
    expect((screen.getByTestId("item-recipes") as HTMLDetailsElement).open).toBe(true)
    cleanup()

    stubPivotFetch({ ...PIVOT, typicalCycleSales: 60 })
    renderItem()
    await screen.findByTestId("item-recipes")
    const section = screen.getByTestId("item-recipes") as HTMLDetailsElement
    expect(section.open).toBe(false)
    section.open = true
    fireEvent(section, new Event("toggle"))
    await waitFor(() => expect((screen.getByTestId("item-recipes") as HTMLDetailsElement).open).toBe(true))
  })

  it("filters the feed by event type", async () => {
    stubPivotFetch()
    renderItem()

    await waitFor(() => {
      expect(screen.getAllByTestId("item-feed-row")).toHaveLength(3)
    })
    fireEvent.change(screen.getByTestId("item-type-filter"), { target: { value: "trade" } })
    const rows = screen.getAllByTestId("item-feed-row")
    expect(rows).toHaveLength(1)
    expect(rows[0]).toHaveTextContent("coilysiren sold 2 Mortar")
  })

  it("honors a ?q= deep link by filtering the feed", async () => {
    stubPivotFetch()
    renderItem("/item?id=Mortar&q=reihtnog")

    await waitFor(() => {
      expect(screen.getByTestId("item-filter")).toHaveValue("reihtnog")
    })
    const rows = screen.getAllByTestId("item-feed-row")
    expect(rows).toHaveLength(1)
    expect(rows[0]).toHaveTextContent("Reihtnog crafted 4 Mortar")
  })

  it("prompts for a selection when no ?id= is present", async () => {
    stubPivotFetch()
    renderItem("/item")

    await waitFor(() => {
      expect(screen.getByTestId("item-missing")).toBeInTheDocument()
    })
    expect(screen.queryByTestId("item-pill")).not.toBeInTheDocument()
  })

  it("shows the empty state for an item with no recorded events", async () => {
    stubPivotFetch({
      ...PIVOT,
      feed: [],
      tradeCount: 0,
      craftCount: 0,
      summary: { ...PIVOT.summary, crafters: [] },
    })
    renderItem()

    await waitFor(() => {
      expect(screen.getByTestId("item-empty")).toBeInTheDocument()
    })
  })

  it("shows a shelf offer for an item nobody has traded or made yet (COI-4518)", async () => {
    stubPivotFetch({
      ...PIVOT,
      feed: [],
      tradeCount: 0,
      craftCount: 0,
      summary: { ...PIVOT.summary, crafters: [] },
    })
    renderItem()

    await waitFor(() => {
      expect(screen.getByTestId("item-demand")).toBeInTheDocument()
    })
    expect(screen.getByTestId("item-empty")).toBeInTheDocument()
  })

  it("redirects a retired ?item= link to the ?id= page, filters intact", async () => {
    stubPivotFetch()
    renderItem("/item?item=MortarItem&q=reihtnog")

    await waitFor(() => {
      expect(screen.getByTestId("where")).toHaveTextContent("/item?q=reihtnog&id=Mortar")
    })
    await waitFor(() => {
      expect(screen.getAllByTestId("item-feed-row")).toHaveLength(1)
    })
  })

  it("shows every recipe that makes it, main recipe first, and what it goes into on request", async () => {
    stubPivotFetch()
    renderItem()

    await waitFor(() => {
      expect(screen.getAllByTestId("recipe-card")).toHaveLength(2)
    })
    const cards = screen.getAllByTestId("recipe-card")
    expect(cards[0]).toHaveAttribute("id", "recipe-Mortar")
    expect(cards[0]).toHaveTextContent("main recipe")
    expect(cards[0]).toHaveTextContent("Masonry Table")
    expect(cards[0]).not.toHaveTextContent("Object")
    expect(cards[1]).toHaveAttribute("id", "recipe-BakedMortar")
    expect(screen.getByRole("heading", { name: /Everything about Mortar/ })).toBeInTheDocument()
    // The whole graph stays unloaded until asked for.
    expect(screen.queryByTestId("item-used-in-list")).not.toBeInTheDocument()
    fireEvent.click(screen.getByTestId("item-load-uses"))
    await waitFor(() => {
      expect(screen.getByTestId("item-used-in-list")).toHaveTextContent("Stone Wall")
    })
    expect(screen.getByRole("link", { name: "Stone Wall" })).toHaveAttribute(
      "href",
      "/item?id=StoneWall#recipe-StoneWall",
    )
  })

  it("lands on and focuses the recipe card a /recipe redirect anchors to", async () => {
    stubPivotFetch()
    renderItem("/item?id=Mortar#recipe-BakedMortar")

    await waitFor(() => {
      expect(document.getElementById("recipe-BakedMortar")).toHaveFocus()
    })
  })

  it("says so when no recipe makes the item", async () => {
    stubPivotFetch({ ...PIVOT, item: "SandItem" })
    renderItem("/item?id=Sand")

    await waitFor(() => {
      expect(screen.getByTestId("item-no-recipe")).toHaveTextContent("No recipe makes Sand as its main product.")
    })
  })

  it("answers price, buy, sell and make under the name, each jumping to its section (COI-4723)", async () => {
    stubPivotFetch()
    renderItem()

    const buy = await screen.findByTestId("item-answer-buy")
    expect(buy).toHaveTextContent("coilysiren's Store, 8 in stock (from past sales)")
    expect(screen.getByTestId("item-answer-sell")).toHaveTextContent("rei, wants 5")
    await waitFor(() => {
      expect(screen.getByTestId("item-answer-make")).toHaveTextContent("At Masonry Table1 more way")
    })
    const list = screen.getByTestId("item-answers")
    const targets = [...list.querySelectorAll("a")].map((a) => a.getAttribute("href") ?? "")
    expect(targets).toEqual(["#price-suggestion", "#where-to-buy", "#who-is-buying", "#how-to-make"])
    for (const hash of targets) expect(document.querySelector(hash)).not.toBeNull()
  })

  it("answers with a stocked shelf before a cheaper remembered sale (COI-4723)", async () => {
    const offer = { owner: "rei", quantity: 3, currency: "Credit" }
    stubPivotFetch({
      ...PIVOT,
      summary: {
        ...PIVOT.summary,
        supply: {
          ...PIVOT.summary.supply,
          offers: [
            { ...offer, store: "Old Stall", price: 1, source: "history" },
            { ...offer, store: "Open Stall", price: 2, source: "live" },
          ],
        },
      },
    })
    renderItem()

    const buy = await screen.findByTestId("item-answer-buy")
    expect(buy).toHaveTextContent("Open Stall, 3 in stock")
    expect(buy).not.toHaveTextContent("from past sales")
  })

  it("degrades when the pivot fetch fails", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("boom", { status: 500 })))
    renderItem()

    await waitFor(() => {
      expect(screen.getByTestId("item-error")).toBeInTheDocument()
    })
    // A failed market makes no claim about who sells it.
    expect(screen.queryByTestId("item-answer-buy")).toBeNull()
  })
})

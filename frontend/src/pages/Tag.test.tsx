import { cleanup, render, screen, waitFor, within } from "@testing-library/react"
import { MemoryRouter, useLocation } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import Tag from "./Tag"
import { resetCatalog } from "../lib/itemLookup"
import { SEARCH_INDEX } from "../test/searchIndex"

const PRICES = {
  tag: "Wood",
  live: true,
  members: [
    {
      item: "BirchLogItem",
      name: "Birch Log",
      norm: { basis: "all", n: 9, referencePrice: 1.25 },
      offer: { store: "A", price: 0.5, currency: "A Credit" },
      quantity: 2,
      stores: ["A", "B"],
    },
    { item: "OakLogItem", name: "Oak Log", norm: { basis: null, n: 0 }, offer: null, quantity: 0, stores: [] },
  ],
}

let prices: () => Response

function respond(url: string): Response {
  if (url.startsWith("/preview/recipes.json")) return new Response(JSON.stringify(SEARCH_INDEX))
  if (url.startsWith("/preview/tag-prices.json")) return prices()
  return new Response("nope", { status: 502 })
}

function Where() {
  const loc = useLocation()
  return <p data-testid="where">{`${loc.pathname}${loc.search}`}</p>
}

function renderTag(entry: string) {
  return render(
    <MemoryRouter initialEntries={[entry]}>
      <Tag />
      <Where />
    </MemoryRouter>,
  )
}

beforeEach(() => {
  resetCatalog()
  prices = () => new Response(JSON.stringify(PRICES))
  vi.stubGlobal("fetch", vi.fn(async (url: string) => respond(url)))
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe("Tag", () => {
  it("lists every member with its usual price and cheapest shelf price", async () => {
    renderTag("/tag?id=Wood")
    await waitFor(() => expect(screen.getAllByTestId("tag-row")).toHaveLength(3))
    const [birch, oak, rib] = screen.getAllByTestId("tag-row")
    await waitFor(() => expect(birch).toHaveTextContent("1.25"))
    expect(birch).toHaveTextContent("A Credit")
    expect(within(birch).getByRole("link", { name: "Birch Log" })).toHaveAttribute("href", "/item?id=BirchLog")
    expect(oak).toHaveTextContent("no past sales yet")
    expect(oak).toHaveTextContent("not on sale")
    // A member the read left out costs its own row and no other.
    expect(rib).toHaveTextContent("unavailable")
    expect(screen.getByTestId("tag-on-sale")).toHaveTextContent("2 on sale now across 2 stores")
  })

  it("leads with one price for the whole tag, and the cheapest member on a shelf", async () => {
    renderTag("/tag?id=Wood")
    const summary = await screen.findByTestId("tag-price-summary")
    await waitFor(() => expect(summary).toHaveTextContent("A Wood usually sells for"))
    expect(summary).toHaveTextContent("0.5")
    expect(within(summary).getByRole("link", { name: "Birch Log" })).toHaveAttribute("href", "/item?id=BirchLog")
    expect(summary).toHaveTextContent("at A")
  })

  it("prices the whole tag in one request", async () => {
    renderTag("/tag?id=Wood")
    await screen.findByTestId("tag-price-summary")
    const asked = vi.mocked(fetch).mock.calls.map(([url]) => String(url))
    expect(asked.filter((url) => url.startsWith("/preview/tag-prices.json"))).toHaveLength(1)
    expect(asked.some((url) => url.startsWith("/preview/item.json"))).toBe(false)
  })

  it("shows the headline price while the recipe list is still loading", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) =>
        url.startsWith("/preview/recipes.json") ? new Promise<Response>(() => {}) : Promise.resolve(respond(url)),
      ),
    )
    renderTag("/tag?id=wood")
    const summary = await screen.findByTestId("tag-price-summary")
    expect(summary).toHaveTextContent("A Wood usually sells for")
    expect(within(summary).getByRole("link", { name: "Birch Log" })).toBeInTheDocument()
    expect(screen.getByText(/takes any of these 2 items/)).toBeInTheDocument()
    expect(screen.queryByTestId("tag-row")).toBeNull()
    const [first] = vi.mocked(fetch).mock.calls
    expect(String(first[0])).toContain("/preview/tag-prices.json")
  })

  it("says stock is unknown, not sold out, when the shelves could not be read", async () => {
    const unread = PRICES.members.map((m) => ({ ...m, offer: null, quantity: 0, stores: [] }))
    prices = () => new Response(JSON.stringify({ ...PRICES, live: false, members: unread }))
    renderTag("/tag?id=Wood")
    const summary = await screen.findByTestId("tag-price-summary")
    expect(summary).toHaveTextContent("Unknown")
    expect(screen.getAllByTestId("tag-row")[0]).toHaveTextContent("store stock unknown")
    expect(screen.queryByTestId("tag-on-sale")).toBeNull()
  })

  it("keeps the tag's list on screen when prices fail", async () => {
    prices = () => new Response("nope", { status: 502 })
    renderTag("/tag?id=Wood")
    await waitFor(() => expect(screen.getAllByTestId("tag-row")).toHaveLength(3))
    await waitFor(() => expect(screen.getByText(/Prices can't load right now/)).toBeInTheDocument())
  })

  it("takes any capitals and rewrites the URL to the tag's own", async () => {
    renderTag("/tag?id=wood")
    await waitFor(() => expect(screen.getAllByTestId("tag-row")).toHaveLength(3))
    expect(screen.getByTestId("where")).toHaveTextContent("/tag?id=Wood")
  })

  it("says so when no tag has the name", async () => {
    renderTag("/tag?id=Nonsense")
    await waitFor(() => expect(screen.getByTestId("tag-unknown")).toBeInTheDocument())
  })

  it("lists what is on sale first, cheapest first, and the rest after (COI-4723)", async () => {
    const [birch, oak] = PRICES.members
    const stocked = { ...oak, offer: { store: "B", price: 0.2, currency: "B Credit" }, quantity: 1, stores: ["B"] }
    prices = () => new Response(JSON.stringify({ ...PRICES, members: [birch, stocked] }))
    renderTag("/tag?id=Wood")

    const list = await screen.findByTestId("tag-list-on-sale")
    const [first, second] = within(list).getAllByTestId("tag-row")
    expect(first).toHaveTextContent("Oak Log")
    expect(second).toHaveTextContent("Birch Log")
    expect(within(screen.getByTestId("tag-list")).getAllByTestId("tag-row")).toHaveLength(1)
    expect(screen.getByRole("heading", { name: "Everything else" })).toBeInTheDocument()
  })
})

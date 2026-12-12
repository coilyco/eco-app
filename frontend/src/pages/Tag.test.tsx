import { cleanup, render, screen, waitFor, within } from "@testing-library/react"
import { MemoryRouter, useLocation } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import Tag from "./Tag"
import { resetCatalog } from "../lib/itemLookup"
import { SEARCH_INDEX } from "../test/searchIndex"

function pivot(item: string, norm: object, offers: object[] = []) {
  return {
    item,
    summary: { live: true, crafters: [], supply: { offers }, demand: { offers: [] } },
    norm,
  }
}

function respond(url: string): Response {
  if (url.startsWith("/preview/recipes.json")) return new Response(JSON.stringify(SEARCH_INDEX))
  if (url.includes("BirchLogItem")) {
    const offers = [
      { store: "B", owner: "b", price: 3, quantity: 1, currency: "B Credit", source: "live" },
      { store: "A", owner: "a", price: 0.5, quantity: 1, currency: "A Credit", source: "live" },
    ]
    return new Response(JSON.stringify(pivot("BirchLogItem", { basis: "all", n: 9, referencePrice: 1.25 }, offers)))
  }
  if (url.includes("OakLogItem")) return new Response(JSON.stringify(pivot("OakLogItem", { basis: null, n: 0 })))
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
    // One failed read costs its own row and no other.
    expect(rib).toHaveTextContent("unavailable")
  })

  it("leads with one price for the whole tag, and the cheapest member on a shelf", async () => {
    renderTag("/tag?id=Wood")
    const summary = await screen.findByTestId("tag-price-summary")
    await waitFor(() => expect(summary).toHaveTextContent("A Wood usually sells for"))
    expect(summary).toHaveTextContent("0.5")
    expect(within(summary).getByRole("link", { name: "Birch Log" })).toHaveAttribute("href", "/item?id=BirchLog")
    expect(summary).toHaveTextContent("at A")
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
})

import { cleanup, render, screen, waitFor, within } from "@testing-library/react"
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import Find from "./Find"
import { resetCatalog } from "../lib/itemLookup"
import { SEARCH_INDEX } from "../test/searchIndex"

function Where() {
  const { pathname, search } = useLocation()
  return <output data-testid="where">{pathname + search}</output>
}

function renderFind(q: string) {
  return render(
    <MemoryRouter initialEntries={[`/find?q=${encodeURIComponent(q)}`]}>
      <Routes>
        <Route path="/find" element={<Find />} />
        <Route path="*" element={<Where />} />
      </Routes>
    </MemoryRouter>,
  )
}

// What price_by_stage answers for the words these tests send it.
const ANSWERS: Record<string, unknown> = {
  "wood log pricing": { resolved: null, kind: "tag", tag: "Wood", tagName: "Wood" },
  "birch log": { resolved: "Birch Log", itemId: "BirchLogItem" },
}

beforeEach(() => {
  resetCatalog()
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      if (url.startsWith("/preview/recipes.json")) return new Response(JSON.stringify(SEARCH_INDEX))
      const words = decodeURIComponent(url.split("item=")[1] ?? "")
      return new Response(JSON.stringify(ANSWERS[words] ?? { resolved: null, candidates: [] }))
    }),
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe("Find", () => {
  it.each([
    ["wood log pricing", "/tag?id=Wood"],
    ["birch log", "/item?id=BirchLog"],
  ])("sends %s on to %s", async (q, to) => {
    renderFind(q)
    await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent(to))
  })

  it("says plainly when nothing has the name", async () => {
    renderFind("zzzz")
    await waitFor(() => expect(screen.getByTestId("find-none")).toBeInTheDocument())
  })

  it("asks for words when there are none", () => {
    renderFind("")
    expect(screen.getByTestId("find-blank")).toBeInTheDocument()
  })

  it("offers three example searches that run the search, and no empty label card", () => {
    renderFind("")
    const links = within(screen.getByTestId("find-examples")).getAllByRole("link")
    expect(links.map((a) => [a.textContent, a.getAttribute("href")])).toEqual([
      ["birch log", "/find?q=birch%20log"],
      ["wood log", "/find?q=wood%20log"],
      ["au3", "/find?q=au3"],
    ])
    expect(screen.queryByText("Price search")).not.toBeInTheDocument()
  })
})

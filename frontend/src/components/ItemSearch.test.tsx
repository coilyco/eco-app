import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import ItemSearch from "./ItemSearch"
import { resetCatalog } from "../lib/itemLookup"
import { SEARCH_INDEX } from "../test/searchIndex"

function Where() {
  const { pathname, search } = useLocation()
  return <output data-testid="where">{pathname + search}</output>
}

function renderBox() {
  return render(
    <MemoryRouter initialEntries={["/"]}>
      <ItemSearch />
      <Routes>
        <Route path="*" element={<Where />} />
      </Routes>
    </MemoryRouter>,
  )
}

const fetcher = vi.fn(async () => new Response(JSON.stringify(SEARCH_INDEX), { status: 200 }))

beforeEach(() => {
  resetCatalog()
  fetcher.mockClear()
  vi.stubGlobal("fetch", fetcher)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const box = () => screen.getByRole("combobox", { name: /find a price for any item or tag/i })

describe("ItemSearch", () => {
  it("loads nothing until the box is used", () => {
    renderBox()
    expect(fetcher).not.toHaveBeenCalled()
  })

  it("asks /find on Enter", () => {
    renderBox()
    fireEvent.change(box(), { target: { value: "wood log pricing" } })
    fireEvent.submit(screen.getByTestId("item-search"))
    expect(screen.getByTestId("where")).toHaveTextContent("/find?q=wood%20log%20pricing")
  })

  it("arrows into a suggestion and goes straight to its page", async () => {
    renderBox()
    fireEvent.change(box(), { target: { value: "wood log" } })
    await waitFor(() => expect(screen.getAllByRole("option").length).toBeGreaterThan(0))
    fireEvent.keyDown(box(), { key: "ArrowDown" })
    expect(screen.getAllByRole("option")[0]).toHaveAttribute("aria-selected", "true")
    fireEvent.submit(screen.getByTestId("item-search"))
    expect(screen.getByTestId("where")).toHaveTextContent("/tag?id=Wood")
  })

  it("closes the list on Escape", async () => {
    renderBox()
    fireEvent.change(box(), { target: { value: "birch" } })
    await waitFor(() => expect(box()).toHaveAttribute("aria-expanded", "true"))
    fireEvent.keyDown(box(), { key: "Escape" })
    expect(box()).toHaveAttribute("aria-expanded", "false")
  })
})

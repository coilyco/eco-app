import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { afterEach, describe, expect, it, vi } from "vitest"
import type { CatalogLaw } from "../lib/lawsApi"
import Laws from "./Laws"

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

const LAWS: CatalogLaw[] = [
  {
    key: "road-block-pay",
    rank: 1,
    title: "Pay citizens for building road",
    kinds: ["Pay", "District"],
    trigger: ["Tamp Road"],
    condition: ["Action Location inside <road district>"],
    effect: ["Pay Citizen <amount> from Treasury"],
    lawText: "On event Tamp Road\n then Pay Citizen 0.01 <citizen> Credit",
    variations: ["tool restriction"],
    guard: "pass",
    card: "/laws/road-block-pay.svg",
  },
  {
    key: "tree-felling-prevent",
    rank: 35,
    title: "Prevent felling immature trees outside districts",
    kinds: ["Prevent", "District"],
    trigger: ["Chop Tree"],
    condition: [],
    effect: ["Prevent"],
    lawText: "",
    variations: [],
    guard: "repeal",
    card: null,
  },
]

function serve(laws: CatalogLaw[] | null) {
  const fetchMock = vi.fn(() =>
    Promise.resolve(
      laws
        ? new Response(JSON.stringify({ laws }), { status: 200, headers: { "Content-Type": "application/json" } })
        : new Response(JSON.stringify({ error: "no law catalog is mounted" }), { status: 404 }),
    ),
  )
  vi.stubGlobal("fetch", fetchMock)
  return fetchMock
}

function open(path = "/laws") {
  render(
    <MemoryRouter initialEntries={[path]}>
      <Laws />
    </MemoryRouter>,
  )
}

describe("Laws page", () => {
  it("lists every law as text from eco-app's own catalog route", async () => {
    const fetchMock = serve(LAWS)
    open()
    await waitFor(() => expect(screen.getByTestId("law-road-block-pay")).toBeInTheDocument())
    expect(screen.getByTestId("law-tree-felling-prevent")).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledWith("/preview/laws.json", expect.anything())
    const road = screen.getByTestId("law-road-block-pay")
    expect(road).toHaveTextContent("Triggers")
    expect(road).toHaveTextContent("Tamp Road")
    expect(road).toHaveTextContent("Pay Citizen <amount> from Treasury")
    expect(road).toHaveTextContent("Pay Citizen 0.01 <citizen> Credit")
    expect(screen.getByTestId("laws-count")).toHaveTextContent("Showing 2 of 2")
  })

  it("shows a law's card only once it is focused", async () => {
    serve(LAWS)
    open()
    const button = await screen.findByTestId("focus-road-block-pay")
    expect(screen.queryByTestId("card-road-block-pay")).toBeNull()
    fireEvent.click(button)
    const card = await screen.findByTestId("card-road-block-pay")
    expect(card.querySelector("img")).toHaveAttribute("src", "/laws/road-block-pay.svg")
    expect(screen.queryByTestId("focus-tree-felling-prevent")).toBeNull()
  })

  it("opens focused from a shared link", async () => {
    serve(LAWS)
    open("/laws?law=road-block-pay")
    expect(await screen.findByTestId("card-road-block-pay")).toBeInTheDocument()
  })

  it("filters by plain words", async () => {
    serve(LAWS)
    open("/laws?q=stop+cutting+trees")
    await waitFor(() => expect(screen.getByTestId("laws-count")).toHaveTextContent("Showing 1 of 2"))
    expect(screen.getByTestId("law-tree-felling-prevent")).toBeInTheDocument()
    expect(screen.queryByTestId("law-road-block-pay")).toBeNull()
  })

  it("says so when no catalog is mounted", async () => {
    serve(null)
    open()
    expect(await screen.findByTestId("laws-error")).toBeInTheDocument()
  })
})

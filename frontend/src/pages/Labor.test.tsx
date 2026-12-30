import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { afterEach, describe, expect, it, vi } from "vitest"
import Labor, { lacking } from "./Labor"
import type { LaborBoard, TownGap } from "../lib/laborApi"

const gap = (skill: string, over: Partial<TownGap> = {}): TownGap => ({
  skill,
  holders: [{ name: "Ada", level: 3, town: null, active: true }],
  holderCount: 1,
  townlessCount: 1,
  ...over,
})

const BOARD: LaborBoard = {
  fetchedAtISO: "2026-12-30T01:00:00+00:00",
  warnings: [],
  available: { orders: true, towns: true, skills: true },
  orders: [
    { recipe: "Lumber", table: "Carpentry Table", owner: "Ada", laborLeft: 1830.6, laborTotal: 2400, requiredSkills: [{ name: "Carpentry", level: 2 }], location: { x: 1, y: 2, z: 3 }, nearestTown: "Riverton" },
    { recipe: "Clay", table: "Dig", owner: null, laborLeft: 90, laborTotal: 90, requiredSkills: [], location: null, nearestTown: null },
  ],
  towns: [
    { name: "Riverton", location: null, active: true, citizenCount: 2, citizens: [], missing: [gap("Smithing", { holderCount: 0, holders: [], townlessCount: 0 }), gap("A"), gap("B"), gap("C"), gap("D"), gap("E")] },
    { name: "Ghost", location: null, active: false, citizenCount: 0, citizens: [], missing: [] },
  ],
  players: [
    { name: "Ada", town: null, active: true, specialties: [{ name: "Carpentry", level: 3 }] },
    { name: "Bob", town: "Riverton", active: true, specialties: [{ name: "Carpentry", level: 1 }] },
  ],
}

function serve(payload: unknown, ok = true) {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(payload), { status: ok ? 200 : 500 })))
}

function open() {
  return render(
    <MemoryRouter initialEntries={["/labor"]}>
      <Labor />
    </MemoryRouter>,
  )
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe("Labor", () => {
  it("lists the work with whole-number labor, most labor first", async () => {
    serve(BOARD)
    open()
    await waitFor(() => expect(screen.getAllByTestId("labor-order")).toHaveLength(2))
    const [first, second] = screen.getAllByTestId("labor-order")
    expect(first.textContent).toContain("1,831 of 2,400")
    expect(first.textContent).toContain("Carpentry 2")
    expect(second.textContent).toContain("Unclaimed")
    expect(second.textContent).toContain("No skill needed")
  })

  it("marks each order for a chosen player, by the level they hold", async () => {
    serve(BOARD)
    open()
    await waitFor(() => expect(screen.getAllByTestId("labor-order")).toHaveLength(2))
    fireEvent.change(screen.getByTestId("labor-who"), { target: { value: "Bob" } })
    expect(screen.getAllByTestId("labor-fit").map((n) => n.textContent)).toEqual(["Needs Carpentry 2", "You can do this"])
    fireEvent.change(screen.getByTestId("labor-who"), { target: { value: "Ada" } })
    expect(screen.getAllByTestId("labor-fit").map((n) => n.textContent)).toEqual(["You can do this", "You can do this"])
  })

  it("shows each town's top gaps, folds the rest, and names a skill nobody holds", async () => {
    serve(BOARD)
    open()
    await waitFor(() => expect(screen.getAllByTestId("labor-town")).toHaveLength(2))
    const [riverton, ghost] = screen.getAllByTestId("labor-town")
    expect(within(riverton).getAllByTestId("labor-gap").length).toBeGreaterThanOrEqual(5)
    expect(riverton.textContent).toContain("Nobody holds it yet")
    expect(riverton.textContent).toContain("1 with no town")
    expect(within(riverton).getByRole("link", { name: "See the skills" }).getAttribute("href")).toBe("/jobs")
    expect(within(riverton).getByText("More professions")).toBeTruthy()
    expect(ghost.textContent).toContain("inactive")
    expect(within(ghost).getByTestId("labor-town-complete")).toBeTruthy()
  })

  it("lists players with no town", async () => {
    serve(BOARD)
    open()
    await waitFor(() => expect(screen.getByTestId("labor-townless")).toBeTruthy())
    expect(screen.getByTestId("labor-townless").textContent).toContain("Ada")
    expect(screen.getByTestId("labor-townless").textContent).not.toContain("Bob")
  })

  it("names a source that did not answer instead of showing it as empty", async () => {
    serve({ ...BOARD, warnings: ["towns: HTTP 503"], available: { orders: true, towns: false, skills: true }, towns: [] })
    open()
    await waitFor(() => expect(screen.getByTestId("labor-towns-missing")).toBeTruthy())
    expect(screen.getByTestId("labor-warnings").textContent).toContain("towns: HTTP 503")
    expect(screen.queryByTestId("labor-towns-empty")).toBeNull()
  })

  it("says plainly when no work waits, and when the board cannot load at all", async () => {
    serve({ ...BOARD, orders: [] })
    open()
    await waitFor(() => expect(screen.getByTestId("labor-orders-empty")).toBeTruthy())
    cleanup()
    serve({}, false)
    open()
    await waitFor(() => expect(screen.getByTestId("labor-error")).toBeTruthy())
  })
})

describe("lacking", () => {
  it("is the needs a player holds too little of", () => {
    const player = { name: "A", town: null, active: true, specialties: [{ name: "Mining", level: 1 }] }
    expect(lacking(player, [{ name: "Mining", level: 1 }, { name: "Smithing", level: 1 }])).toEqual([{ name: "Smithing", level: 1 }])
  })
})

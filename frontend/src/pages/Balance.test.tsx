import { cleanup, render, screen, waitFor, within } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { afterEach, describe, expect, it, vi } from "vitest"
import Balance from "./Balance"
import type { BalancePart, BalancePayload, RecipeSide } from "../lib/balanceApi"

const part = (item: string, name: string, quantity: number): BalancePart => ({
  item,
  displayName: name,
  quantity,
  isTag: false,
})

const side = (hides: number): RecipeSide => ({
  ingredients: [part("IronBarItem", "Iron Bar", 12), part("LeatherHideItem", "Leather Hide", hides)],
  product: part("IronPickaxeItem", "Iron Pickaxe", 1),
  byproducts: [],
  laborCost: 250,
  craftMinutes: 0.5,
  skill: { name: "BlacksmithSkill", level: 1 },
})

const PAYLOAD: BalancePayload = {
  settings: {
    available: true,
    source: { commit: "1bcdd71", committedAt: "2026-12-20T04:28:48Z" },
    files: [
      { file: "Settlements", changes: [{ setting: "MinInfluence[0]", vanilla: 250, ours: 871 }] },
      { file: "Difficulty", changes: [{ setting: "GameSettings.GameSpeed", vanilla: "Normal", ours: "Slow" }] },
    ],
  },
  recipes: {
    state: "current",
    note: null,
    exportedAtISO: "2026-12-28T09:03:23Z",
    recipes: [
      {
        recipe: "IronPickaxeRecipe",
        displayName: "Iron Pickaxe",
        mod: "server override",
        change: "changed",
        vanilla: side(8),
        ours: side(4),
        fields: ["ingredients"],
      },
      {
        recipe: "RawFishAndWasteRecipe",
        displayName: "Raw Fish and Animal Waste",
        mod: "FishingReloaded",
        change: "new",
        vanilla: null,
        ours: { ...side(0), ingredients: [part("RawFishItem", "Raw Fish", 3)] },
        fields: [],
      },
    ],
  },
}

function serve(payload: BalancePayload) {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(payload))))
}

function open() {
  return render(
    <MemoryRouter initialEntries={["/balance"]}>
      <Balance />
    </MemoryRouter>,
  )
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe("Balance", () => {
  it("shows each setting as vanilla beside ours, and the commit and dates it reflects", async () => {
    serve(PAYLOAD)
    open()
    await waitFor(() => expect(screen.getAllByTestId("balance-settings-file")).toHaveLength(2))
    const settlements = screen.getAllByTestId("balance-settings-file")[0]
    const cells = within(settlements).getAllByRole("cell").map((c) => c.textContent)
    expect(cells).toEqual(["MinInfluence[0]", "250", "871"])
    expect(screen.getByTestId("balance-settings-source").textContent).toContain("2026-12-20 UTC, commit 1bcdd71")
    expect(screen.getByTestId("balance-recipes-source").textContent).toContain("2026-12-28 UTC")
  })

  it("puts a changed recipe beside the base game and a modded one in the closed section", async () => {
    serve(PAYLOAD)
    open()
    await waitFor(() => expect(screen.getAllByTestId("balance-recipe")).toHaveLength(2))
    const [changed, added] = screen.getAllByTestId("balance-recipe")
    expect(changed.textContent).toContain("In: 12 Iron Bar, 8 Leather Hide")
    expect(changed.textContent).toContain("In: 12 Iron Bar, 4 Leather Hide")
    expect(added.textContent).toContain("—")
    expect(added.textContent).toContain("Out: 1 Iron Pickaxe")
    expect(screen.getByTestId("balance-added").hasAttribute("open")).toBe(false)
    expect(screen.getByTestId("balance-changed").hasAttribute("open")).toBe(true)
  })

  it("says plainly when the recipe export is out of date and lists no recipes", async () => {
    serve({
      ...PAYLOAD,
      recipes: {
        state: "stale",
        note: "The server's recipe export is out of date, so no recipe changes are shown until it is refreshed.",
        exportedAtISO: null,
        recipes: [],
      },
    })
    open()
    await waitFor(() => expect(screen.getByTestId("balance-stale")).toBeTruthy())
    expect(screen.getByTestId("balance-stale").textContent).toContain("out of date")
    expect(screen.queryByTestId("balance-recipe")).toBeNull()
    expect(screen.queryByTestId("balance-recipes-source")).toBeNull()
  })
})

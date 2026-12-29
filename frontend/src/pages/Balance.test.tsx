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
    available: true,
    source: { commit: "748b9cf", committedAt: "2026-12-28T16:10:51Z" },
    recipes: [
      {
        recipe: "IronPickaxe",
        displayName: "Iron Pickaxe",
        mod: "server override",
        baseline: "base game",
        vanilla: side(8),
        ours: side(4),
        fields: ["ingredients"],
      },
      {
        recipe: "ButcherMeatStock",
        displayName: "Meat Stock",
        mod: "FishingReloaded",
        baseline: "as imported",
        vanilla: { ...side(0), ingredients: [part("AnimalWasteItem", "Animal Waste", 2)] },
        ours: { ...side(0), ingredients: [part("AnimalWasteItem", "Animal Waste", 6)] },
        fields: ["ingredients"],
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
    expect(screen.getByTestId("balance-recipes-source").textContent).toContain("2026-12-28 UTC, commit 748b9cf")
  })

  it("groups recipes by mod, each beside its baseline, with the changed field in bold", async () => {
    serve(PAYLOAD)
    open()
    await waitFor(() => expect(screen.getAllByTestId("balance-recipe")).toHaveLength(2))
    const [override, mod] = screen.getAllByTestId("balance-recipe")
    // The base game comparison leads even though "FishingReloaded" sorts first.
    expect(screen.getAllByTestId("balance-mod")[0].textContent).toContain("server override")
    expect(override.textContent).toContain("In: 12 Iron Bar, 8 Leather Hide")
    expect(override.textContent).toContain("In: 12 Iron Bar, 4 Leather Hide")
    expect(mod.textContent).toContain("In: 2 Animal Waste")
    expect(mod.textContent).toContain("In: 6 Animal Waste")
    expect([...mod.querySelectorAll("strong")].map((n) => n.textContent)).toEqual(["In: 2 Animal Waste"])
    const heads = screen.getAllByRole("columnheader").map((h) => h.textContent)
    expect(heads).toContain("Base game")
    expect(heads).toContain("As imported")
    expect(screen.getAllByTestId("balance-mod")).toHaveLength(2)
  })

  it("says plainly when no recipe differs and when the comparison is missing", async () => {
    serve({ ...PAYLOAD, recipes: { ...PAYLOAD.recipes, recipes: [] } })
    open()
    await waitFor(() => expect(screen.getByTestId("balance-recipes-empty")).toBeTruthy())
    expect(screen.queryByTestId("balance-recipe")).toBeNull()
    cleanup()
    serve({ ...PAYLOAD, recipes: { available: false, source: null, recipes: [] } })
    open()
    await waitFor(() => expect(screen.getByTestId("balance-recipes-missing")).toBeTruthy())
    expect(screen.queryByTestId("balance-recipes-source")).toBeNull()
  })
})

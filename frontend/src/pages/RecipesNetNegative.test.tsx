import { cleanup, render, screen, waitFor, within } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import RecipesNetNegative from "./RecipesNetNegative"
import RecipeRoiBlock, { RoiCompare } from "../components/RecipeRoi"
import type { RecipeRoi, RecipeRoiPayload } from "../lib/recipeRoiApi"

function row(recipe: string, mod: string, net: number | null, extra: Partial<RecipeRoi> = {}): RecipeRoi {
  return {
    recipe,
    displayName: recipe.replace(/Recipe$/, ""),
    product: "LumberItem",
    productName: "Lumber",
    mod,
    lines: [
      {
        role: "product",
        item: "LumberItem",
        displayName: "Lumber",
        isTag: false,
        pricedAs: "LumberItem",
        quantity: 1,
        unitPrice: net == null ? null : 3,
        subtotal: net == null ? null : 3,
        low: net == null ? null : 2.25,
        high: net == null ? null : 3.75,
        spread: net == null ? null : "fallback",
      },
      {
        role: "ingredient",
        item: "Wood",
        displayName: "Wood",
        isTag: true,
        pricedAs: "SoftwoodLogItem",
        quantity: 2,
        unitPrice: 0.5,
        subtotal: 1,
        low: 0.75,
        high: 1.25,
        spread: "fallback",
      },
    ],
    unpriced: net == null ? ["LumberItem"] : [],
    laborCalories: 60,
    craftMinutes: 2,
    outputValue: net == null ? null : 3,
    inputCost: net == null ? null : 3 - net,
    net,
    netLow: net == null ? null : net - 0.5,
    netHigh: net == null ? null : net + 0.5,
    roiPct: net == null ? null : 10,
    netOfLabor: null,
    verdict: net == null ? "unknown" : net > 0 ? "positive" : "negative",
    ...extra,
  }
}

const PAYLOAD: RecipeRoiPayload = {
  view: "recipeRoi",
  basis: "at typical market prices (past cycles)",
  caveat: "",
  source: "test",
  laborPrices: { caloriePrice: 0.001, minutePrice: 0 },
  calorieRate: { perCalorie: 0.001, per1000Calories: 1, method: "community convention" },
  modAttribution: { available: true, note: null },
  coverage: { total: 6, positive: 2, neutral: 0, negative: 2, unknown: 1, skill: 1, research: 0 },
  byMod: [
    { mod: "vanilla", recipes: 3, positive: 2, neutral: 0, negative: 1, unknown: 0, skill: 0, research: 0, totalLoss: -0.2 },
    { mod: "Beekeeping", recipes: 2, positive: 0, neutral: 0, negative: 1, unknown: 1, skill: 1, research: 0, totalLoss: -0.61 },
  ],
  recipes: [row("WaxLumberRecipe", "Beekeeping", -0.61), row("BoardsRecipe", "vanilla", -0.2)],
}

let seen: string[] = []

beforeEach(() => {
  seen = []
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      seen.push(url)
      return new Response(JSON.stringify(PAYLOAD))
    }),
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe("RecipesNetNegative", () => {
  it("groups the losers by mod, worst mod first, and reports coverage", async () => {
    render(
      <MemoryRouter initialEntries={["/recipes/net-negative"]}>
        <RecipesNetNegative />
      </MemoryRouter>,
    )
    await waitFor(() => expect(screen.getAllByTestId("roi-mod-group")).toHaveLength(2))
    expect(seen[0]).toBe("/preview/recipe-roi.json?verdict=negative")
    const groups = screen.getAllByTestId("roi-mod-group")
    expect(within(groups[0]).getByRole("heading").textContent).toContain("Beekeeping")
    expect(screen.getByTestId("roi-coverage").textContent).toContain("2 clearly lose money")
    expect(screen.getByTestId("roi-coverage").textContent).toContain("1 are unknown")
    expect(screen.getByTestId("roi-coverage").textContent).toContain("1 make skill books or scrolls")
    expect(screen.getByTestId("roi-calorie-rate").textContent).toContain("per 1,000 calories")
    expect(screen.getByTestId("roi-calorie-rate").textContent).toContain("community convention")
  })
})

describe("RecipeRoiBlock", () => {
  it("breaks a priced recipe down line by line", () => {
    render(
      <MemoryRouter>
        <RecipeRoiBlock roi={row("LumberRecipe", "vanilla", 2)} />
      </MemoryRouter>,
    )
    expect(screen.getByTestId("roi-verdict").textContent).toContain("net positive")
    expect(screen.getByTestId("roi-summary").textContent).toContain("net +2")
    expect(screen.getByTestId("roi-range").textContent).toContain("+1.5 to +2.5")
    expect(screen.getAllByTestId("roi-line")).toHaveLength(2)
    expect(screen.getByTestId("recipe-roi").textContent).toContain("Softwood Log")
  })

  it("shows labor calories as a cost line with the rate and its method (COI-5374)", () => {
    const base = row("LumberRecipe", "vanilla", 2)
    const labor = {
      role: "labor" as const,
      item: "Calories",
      displayName: "Calories",
      isTag: false,
      pricedAs: null,
      quantity: 60,
      unitPrice: 0.001,
      subtotal: 0.06,
      low: 0.06,
      high: 0.06,
      spread: "rate" as const,
      rateMethod: "community convention",
    }
    render(
      <MemoryRouter>
        <RecipeRoiBlock roi={{ ...base, lines: [...base.lines, labor] }} />
      </MemoryRouter>,
    )
    const line = screen.getByTestId("roi-line-labor").textContent ?? ""
    expect(line).toContain("60 calories")
    expect(line).toContain("per 1,000, community convention")
    expect(screen.getByTestId("roi-labor").textContent).not.toContain("not priced: 60")
  })

  it("labels a skill book as a skill unlock instead of a verdict", () => {
    render(
      <MemoryRouter>
        <RecipeRoiBlock roi={row("CarpentrySkillBookRecipe", "vanilla", null, { verdict: "skill" })} />
      </MemoryRouter>,
    )
    expect(screen.getByTestId("roi-verdict").textContent).toContain("not market-priced: skill unlock")
    expect(screen.getByTestId("roi-skill")).toBeTruthy()
    expect(screen.queryByTestId("roi-unknown")).toBeNull()
  })

  it("never shows a number for an unknown", () => {
    render(
      <MemoryRouter>
        <RecipeRoiBlock roi={row("WeirdRecipe", "vanilla", null)} />
      </MemoryRouter>,
    )
    expect(screen.getByTestId("roi-verdict").textContent).toContain("unknown")
    expect(screen.queryByTestId("roi-summary")).toBeNull()
    expect(screen.getByTestId("roi-unknown").textContent).toContain("LumberItem")
  })

  it("compares alternatives best first", () => {
    render(
      <MemoryRouter>
        <RoiCompare rows={[row("WaxLumberRecipe", "Beekeeping", -0.61), row("LumberRecipe", "vanilla", 0.73)]} />
      </MemoryRouter>,
    )
    const rows = screen.getAllByTestId("roi-compare-row")
    expect(rows[0].textContent).toContain("Lumber")
    expect(rows[0].textContent).toContain("net positive")
    expect(rows[1].textContent).toContain("Beekeeping")
  })
})

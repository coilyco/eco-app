import { describe, expect, it } from "vitest"
import { searchRecipes } from "./recipeSearch"
import type { Recipe } from "./recipesApi"

const recipe = (displayName: string, product: string, ingredients: string[] = []) =>
  ({
    displayName,
    product: { displayName: product },
    ingredients: ingredients.map((i) => ({ displayName: i })),
  }) as Recipe

const LIST = [
  recipe("Anvil", "Anvil", ["Iron Bar"]),
  recipe("Iron Bar", "Iron Bar", ["Iron Concentrate"]),
  recipe("Iron Barrel", "Iron Barrel"),
  recipe("Recycled Iron Bar", "Iron Bar"),
  recipe("Smelt Iron", "Iron Bar", ["Crushed Iron Ore"]),
  recipe("Board", "Board", ["Wood"]),
]

const names = (rows: Recipe[]) => rows.map((r) => r.displayName)

describe("searchRecipes", () => {
  it("leads with the recipe so named, then what else makes it, then near names", () => {
    const { makes, uses } = searchRecipes(LIST, " Iron Bar ")
    expect(names(makes)).toEqual(["Iron Bar", "Recycled Iron Bar", "Smelt Iron", "Iron Barrel"])
    expect(names(uses)).toEqual(["Anvil"])
  })

  it("leaves the list alone with nothing typed", () => {
    expect(searchRecipes(LIST, "  ")).toEqual({ makes: LIST, uses: [] })
  })

  it("puts a word only an ingredient has under uses", () => {
    const { makes, uses } = searchRecipes(LIST, "wood")
    expect(makes).toEqual([])
    expect(names(uses)).toEqual(["Board"])
  })
})

import { describe, expect, it } from "vitest"
import type { CatalogLaw } from "./lawsApi"
import { searchLaws, stem } from "./lawSearch"

function law(key: string, rank: number, title: string, kinds: string[], trigger: string[]): CatalogLaw {
  return { key, rank, title, kinds, trigger, condition: [], effect: [], lawText: "", variations: [], guard: null, card: null }
}

// Titles, kinds and triggers worded the way the catalog words them.
const LAWS = [
  law("road-block-pay", 1, "Pay citizens for building road", ["Pay", "Tax", "District"], ["Tamp Road"]),
  law("harvest-prevent-noncitizen", 2, "Stop non-citizens harvesting or hunting inside town land", ["Prevent", "District"], ["Harvest Or Hunt"]),
  law("trade-sales-tax", 8, "Sales tax on store trades", ["Tax"], ["Currency Trade"]),
  law("tree-felling-tax-stump-pay", 27, "Tax felling a tree and pay back for clearing its stump", ["Tax", "Pay"], ["Chop Tree", "Chop Stump"]),
  law("tree-felling-prevent", 35, "Prevent felling immature or protected trees outside districts", ["Prevent", "District"], ["Chop Tree"]),
  law("play-in-district-toll", 43, "Toll road: tax for playing time spent inside a highway district", ["Tax", "District"], ["Play"]),
  law("dig-prevent", 17, "No digging, mining or explosives inside a district", ["Prevent"], ["Dig Or Mine"]),
]

const keys = (query: string) => searchLaws(LAWS, query).map((l) => l.key)

describe("law search", () => {
  it("lands a player's words on the editor's words, as Echo's /law find does", () => {
    expect(keys("Stop people cutting trees near town")[0]).toBe("tree-felling-prevent")
    expect(keys("Harvest Prevent")[0]).toBe("harvest-prevent-noncitizen")
    // "town" alone matches every district law, which is not what the player asked for.
    expect(keys("Stop people cutting trees near town")).not.toContain("road-block-pay")
  })

  it("finds a law by the plain thing it is about", () => {
    expect(keys("road")[0]).toBe("road-block-pay")
    expect(keys("shop taxes")[0]).toBe("trade-sales-tax")
    expect(keys("ban mining")[0]).toBe("dig-prevent")
    // "toll" also stands in for tax, but a law using the word itself comes first.
    expect(keys("toll")[0]).toBe("play-in-district-toll")
  })

  it("keeps catalog order for an empty query and finds nothing for nonsense", () => {
    expect(keys("  ")).toEqual(LAWS.map((l) => l.key))
    expect(keys("the a of")).toEqual(LAWS.map((l) => l.key))
    expect(keys("xyzzy")).toEqual([])
  })

  it("reduces word forms to one stem", () => {
    expect(stem("cutting")).toBe("cut")
    expect(stem("trees")).toBe("tree")
    expect(stem("taxes")).toBe("tax")
    expect(stem("districts")).toBe("district")
    expect(stem("grass")).toBe("grass")
  })
})

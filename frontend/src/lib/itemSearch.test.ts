import { describe, expect, it, vi } from "vitest"
import { lookUp, type Resolver } from "./itemLookup"
import { buildCatalog, findTag, stripAsking, suggest } from "./itemSearch"
import type { RecipeIndex } from "./recipesApi"
import { SEARCH_INDEX } from "../test/searchIndex"

const catalog = buildCatalog(SEARCH_INDEX as unknown as RecipeIndex)

// What price_by_stage answers for the words these tests send it.
const resolver: Resolver = async (words) => {
  const known: Record<string, { resolved: string; itemId: string }> = {
    "birch log": { resolved: "Birch Log", itemId: "BirchLogItem" },
    "hewn log": { resolved: "Hewn Log", itemId: "HewnLogItem" },
    "birch logs": { resolved: "Birch Log", itemId: "BirchLogItem" },
    iron: { resolved: "Iron Bar", itemId: "IronBarItem" },
  }
  return known[words.toLowerCase()] ?? { resolved: null, candidates: [] }
}

const look = (q: string) => lookUp(q, catalog, resolver)

describe("buildCatalog", () => {
  it("covers every item the graph names, tag members included and skills left out", () => {
    const ids = catalog.items.map((i) => i.id)
    expect(ids).toEqual(expect.arrayContaining(["BirchLogItem", "OakLogItem", "HewnLogItem"]))
    expect(ids).not.toContain("LoggingSkill")
    // Placed objects and stacked blocks have no price, so they are not offered.
    expect(ids).not.toContain("WoodShelfObject")
    expect(ids).not.toContain("BirchLogStacked1Block")
  })

  it("names a tag as players do, from what its members are", () => {
    expect(findTag(catalog, "wood log")?.tag).toBe("Wood")
    expect(findTag(catalog, "wood logs")?.tag).toBe("Wood")
    expect(findTag(catalog, "wood")?.tag).toBe("Wood")
    expect(findTag(catalog, "hewn log")?.tag).toBe("HewnLog")
    expect(findTag(catalog, "log")).toBeNull()
  })
})

describe("stripAsking", () => {
  it.each([
    ["wood log pricing", "wood log"],
    ["how much is a birch log worth?", "birch log"],
    ["price check au3", "au3"],
    ["what should I sell iron for", "iron"],
    ["Bag of Price Tags", "Bag of Price Tags"],
  ])("%s asks about %s", (query, words) => {
    expect(stripAsking(query).text).toBe(words)
  })

  it("notices when the player said tag", () => {
    expect(stripAsking("hewn log tag")).toEqual({ text: "hewn log", wantsTag: true })
  })
})

describe("lookUp", () => {
  it.each([
    ["wood log", "tag", "Wood"],
    ["wood log pricing", "tag", "Wood"],
    ["Wood Log tag", "tag", "Wood"],
    ["birch log", "item", "BirchLogItem"],
    ["birch logs", "item", "BirchLogItem"],
    ["price of birch log", "item", "BirchLogItem"],
    ["iron", "item", "IronBarItem"],
    ["hewn log tag", "tag", "HewnLog"],
  ])("goes straight from %s to the %s %s", async (query, kind, id) => {
    const found = await look(query)
    expect(found.go?.kind).toBe(kind)
    expect(found.go?.kind === "tag" ? found.go.tag.tag : found.go?.item.id).toBe(id)
  })

  it("offers both when the words name an item and a tag", async () => {
    const found = await look("hewn log")
    expect(found.go).toBeNull()
    expect(found.choices.map((c) => c.kind)).toEqual(["item", "tag"])
  })

  it("lists partial matches, and nothing when there are none", async () => {
    expect((await look("oak")).choices.length).toBeGreaterThan(0)
    expect((await look("zzzz")).choices).toEqual([])
  })

  it("asks the resolver only when the words are not an item's own name", async () => {
    const spy = vi.fn(resolver)
    await lookUp("Birch Log", catalog, spy)
    expect(spy).not.toHaveBeenCalled()
    await lookUp("iron", catalog, spy)
    expect(spy).toHaveBeenCalled()
  })

  it("still finds tags and exact names when the resolver is down", async () => {
    const down: Resolver = async () => {
      throw new Error("502")
    }
    expect((await lookUp("wood log", catalog, down)).go?.kind).toBe("tag")
    const lost = await lookUp("iron", catalog, down)
    expect(lost.resolverDown).toBe(true)
    expect(lost.go).toBeNull()
  })

  it("still resolves item words when the catalog did not load", async () => {
    const found = await lookUp("birch log", null, resolver)
    expect(found.go).toEqual({ kind: "item", item: { id: "BirchLogItem", name: "Birch Log" } })
  })
})

describe("suggest", () => {
  it("puts the exact tag first for a tag's players' name", () => {
    expect(suggest(catalog, "wood log")[0]).toMatchObject({ kind: "tag" })
  })

  it("matches the start of any word, in any order", () => {
    const names = suggest(catalog, "log bir").map((h) => (h.kind === "item" ? h.item.name : h.tag.name))
    expect(names).toContain("Birch Log")
  })

  it("offers nothing for an empty box", () => {
    expect(suggest(catalog, "  ")).toEqual([])
  })
})

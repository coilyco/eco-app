import { describe, expect, it } from "vitest"
import { resolveId } from "./itemSearch"

const IDS = ["WheatItem", "HewnLogItem", "HewnLog", "Crop", "SkillScroll"]

describe("resolveId", () => {
  it("takes a page id or a class id in any capitals", () => {
    for (const typed of ["wheat", "Wheat", "WHEAT", "wheatitem", "WheatItem"]) {
      expect(resolveId(IDS, typed)).toBe("WheatItem")
    }
    expect(resolveId(IDS, "crop")).toBe("Crop")
    expect(resolveId(IDS, "skillscroll")).toBe("SkillScroll")
  })

  it("keeps an exact tag apart from the item that shares its name", () => {
    expect(resolveId(IDS, "HewnLog")).toBe("HewnLog")
    expect(resolveId(IDS, "HewnLogItem")).toBe("HewnLogItem")
  })

  it("answers nothing for a name the game does not have", () => {
    expect(resolveId(IDS, "Nonsense")).toBeNull()
  })
})

import { describe, expect, it } from "vitest"
import {
  cellPath,
  clustersOf,
  cleanName,
  type Deed,
  distance,
  foundingOf,
  homesteadsOf,
  TOWN_RADIUS_M,
  townsOf,
  viewAround,
} from "./townLayer"

const WORLD = { x: 2000, z: 2000 }

/** A 4 by 4 homestead whose south-west plot is at (x, z). */
function home(owner: string, x: number, z: number): Deed {
  const plots: [number, number][] = []
  for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) plots.push([x + i * 5, z + j * 5])
  return { name: `Homestead of ${owner}`, owner, plots }
}

describe("townLayer", () => {
  it("starts a town at about 83 metres", () => {
    expect(TOWN_RADIUS_M).toBeCloseTo(83.25, 1)
  })

  it("measures across the world's edge", () => {
    expect(distance([10, 500], [1990, 500], WORLD)).toBe(20)
  })

  it("reads homesteads and leaves other deeds out", () => {
    const deeds = [home("[Admin]Bo", 100, 100), { name: "Bo's Deed", owner: "Bo", plots: [[0, 0] as [number, number]] }]
    expect(homesteadsOf(deeds, WORLD)).toEqual([expect.objectContaining({ owner: "Bo", centre: [110, 110] })])
    expect(cleanName("[Admin]")).toBe("[Admin]")
  })

  it("tells a founded town from a foundation still in draft", () => {
    const deeds: Deed[] = [
      { name: "Riverton Foundation Deed", owner: "Riverton Mayor (draft)", plots: [[660, 530]] },
      { name: "Utopia Foundation Deed", owner: "Utopia Mayor", plots: [[775, 900]] },
    ]
    expect(townsOf(deeds, WORLD).map((t) => [t.name, t.draft])).toEqual([
      ["Riverton", true],
      ["Utopia", false],
    ])
  })

  it("chains neighbors into one cluster and leaves a loner out", () => {
    const homes = homesteadsOf([home("A", 100, 100), home("B", 240, 100), home("C", 380, 100), home("D", 900, 900)], WORLD)
    expect(clustersOf(homes, WORLD).map((c) => c.map((h) => h.owner).sort())).toEqual([["A", "B", "C"]])
  })

  it("finds a founding zone for three close homesteads", () => {
    const found = foundingOf(homesteadsOf([home("A", 500, 500), home("B", 560, 500), home("C", 530, 550)], WORLD), WORLD)
    expect(found.zones).toHaveLength(1)
    expect(found.zones[0]).toMatchObject({ owners: ["A", "B", "C"], count: 3 })
    expect(distance(found.zones[0].best, [540, 527], WORLD)).toBeLessThan(40)
    expect(found.pairs).toEqual([])
  })

  it("finds no zone when the third is too far, and says who needs one more", () => {
    const found = foundingOf(homesteadsOf([home("A", 500, 500), home("B", 560, 500), home("C", 900, 500)], WORLD), WORLD)
    expect(found.zones).toEqual([])
    expect(found.ready).toEqual([])
    expect(found.nearly.length).toBeGreaterThan(0)
    expect(found.pairs.map((p) => p.owners)).toEqual([["A", "B"]])
  })

  it("needs half of a homestead inside the radius, not one corner", () => {
    // Two plots, one at the origin of the group and one far away, is exactly half.
    const split: Deed = { name: "Homestead of C", owner: "C", plots: [[520, 500], [1500, 1500]] }
    const third: Deed = { ...split, plots: [[520, 500], [1500, 1500], [1500, 1505]] }
    const pair = [home("A", 500, 500), home("B", 520, 500)]
    expect(foundingOf(homesteadsOf([...pair, split], WORLD), WORLD).zones).toHaveLength(1)
    expect(foundingOf(homesteadsOf([...pair, third], WORLD), WORLD).zones).toEqual([])
  })

  it("draws cells flipped, with a row's neighbours joined", () => {
    expect(cellPath([[1, 0], [0, 0]], WORLD)).toBe("M0 1995h10v5h-10z")
  })

  it("frames the points with room, and the whole map when there are none", () => {
    expect(viewAround([], WORLD)).toEqual({ x: 0, y: 0, size: 2000 })
    const view = viewAround([[600, 500], [900, 500]], WORLD)
    expect(view.size).toBeCloseTo(300 + TOWN_RADIUS_M * 2, 5)
    expect(view.x + view.size / 2).toBeCloseTo(750, 5)
    expect(view.y + view.size / 2).toBeCloseTo(1500, 5)
  })
})

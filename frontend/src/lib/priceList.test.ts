import { describe, expect, it } from "vitest"
import type { PriceGroup } from "./itemPricesApi"
import { cycleLabel, histogram, pagesFor, priceRows, volumeClass } from "./priceList"

const live: PriceGroup = { cycle: 16, source: "live", tradeCount: 3, prices: [0.6, 1, 1] }
const past: PriceGroup = { cycle: 15, source: "history", tradeCount: 2, prices: [0.7, 0.75] }

describe("priceRows", () => {
  it("keeps every price of every group, repeats included", () => {
    const rows = priceRows([live, past], "")
    expect(rows.map((r) => r.price)).toEqual([0.6, 1, 1, 0.7, 0.75])
    expect(rows.map((r) => r.cycle)).toEqual(["cycle 16", "cycle 16", "cycle 16", "cycle 15", "cycle 15"])
  })

  it("narrows to one group by its key", () => {
    expect(priceRows([live, past], "history-15").map((r) => r.price)).toEqual([0.7, 0.75])
  })
})

describe("histogram", () => {
  it("counts every price exactly once, the top price in the last bin", () => {
    const prices = [0, 1, 2, 3, 4, 5, 5, 5]
    const bins = histogram(prices, 5)
    expect(bins).toHaveLength(5)
    expect(bins.reduce((n, b) => n + b.count, 0)).toBe(prices.length)
    expect(bins[4].count).toBe(4)
    expect(bins[0].low).toBe(0)
    expect(bins[4].high).toBe(5)
  })

  it("makes one bin when every price is equal, and none when there are none", () => {
    expect(histogram([2, 2, 2])).toEqual([{ low: 2, high: 2, count: 3 }])
    expect(histogram([])).toEqual([])
  })

  it("keeps negative prices", () => {
    const bins = histogram([-1, -1, 1], 2)
    expect(bins.map((b) => b.count)).toEqual([2, 1])
  })
})

describe("labels and pages", () => {
  it("names the cycle, or says this cycle when the server could not", () => {
    expect(cycleLabel(live)).toBe("cycle 16")
    expect(cycleLabel({ ...live, cycle: null })).toBe("this cycle")
  })

  it("has at least one page", () => {
    expect(pagesFor(0)).toBe(1)
    expect(pagesFor(100)).toBe(1)
    expect(pagesFor(101)).toBe(2)
    expect(pagesFor(2670)).toBe(27)
  })
})

describe("volumeClass", () => {
  it("cuts at 20 and 50 sales a cycle, and reads no history as low", () => {
    expect(volumeClass(null)).toBe("low")
    expect(volumeClass(undefined)).toBe("low")
    expect(volumeClass(2)).toBe("low")
    expect(volumeClass(19)).toBe("low")
    expect(volumeClass(20)).toBe("middle")
    expect(volumeClass(49)).toBe("middle")
    expect(volumeClass(50)).toBe("high")
    expect(volumeClass(201)).toBe("high")
  })
})

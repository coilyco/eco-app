// @vitest-environment node
/// <reference types="node" />
import { readFileSync, readdirSync } from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"
import { describe, expect, it } from "vitest"

// What a first visit moves, weighed from the build output: the shell and every
// bundled asset, raw, because the service gzips only /preview JSON. Needs a
// build, so it runs apart from `pnpm test`: `just frontend-weight`.

const DIST = path.join(fileURLToPath(import.meta.url), "../../../dist")
// KiB, set just above the 645 the build weighed on 2026-12-20.
const BUDGET_KIB = 700

const overBudget = (bytes: number[]) => bytes.reduce((a, b) => a + b, 0) > BUDGET_KIB * 1024

const shipped = () =>
  ["index.html", ...readdirSync(path.join(DIST, "assets")).map((name) => `assets/${name}`)].map((name) => ({
    name,
    bytes: readFileSync(path.join(DIST, name)).byteLength,
  }))

describe("build weight", () => {
  it("finds the script and stylesheet, so an empty read cannot pass", () => {
    const names = shipped().map((f) => f.name)
    expect(names.some((n) => n.endsWith(".js"))).toBe(true)
    expect(names.some((n) => n.endsWith(".css"))).toBe(true)
  })

  it("stays inside the budget", () => {
    const files = shipped()
    const report = files.map((f) => `${f.name} ${Math.round(f.bytes / 1024)}K`).join("\n")
    expect(overBudget(files.map((f) => f.bytes)), `over ${BUDGET_KIB}K:\n${report}`).toBe(false)
  })

  it("fails a build that grew by 1.5 MiB (negative control)", () => {
    expect(overBudget([...shipped().map((f) => f.bytes), 1.5 * 1024 * 1024])).toBe(true)
  })
})

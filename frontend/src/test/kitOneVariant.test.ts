/// <reference types="node" />
import { readFileSync, readdirSync } from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"
import { describe, expect, it } from "vitest"

// COI-5418: each shared control has one version, so the markup may not reach for
// a look the kit removed. A pure read of the sources, no browser.
const SRC = path.join(fileURLToPath(import.meta.url), "../..")
const REMOVED = /\bk-btn--(ghost|quiet|accent|dual|text)\b|\bk-card--feature\b|\blabel\.k-check\b/

const walk = (dir: string): string[] =>
  readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const full = path.join(dir, e.name)
    if (e.isDirectory()) return e.name === "vendor" || e.name === "test" ? [] : walk(full)
    return /\.(tsx?|css)$/.test(e.name) && !/\.test\./.test(e.name) ? [full] : []
  })

describe("one version of each shared control", () => {
  it("leaves no markup or page style on a look the kit removed", () => {
    const files = walk(SRC)
    expect(files.length).toBeGreaterThan(40)
    const stray = files.filter((f) => REMOVED.test(readFileSync(f, "utf8")))
    expect(stray.map((f) => path.relative(SRC, f))).toEqual([])
  })
})

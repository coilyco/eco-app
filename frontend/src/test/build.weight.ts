// @vitest-environment node
/// <reference types="node" />
import { readFileSync } from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"
import { describe, expect, it } from "vitest"

// What a first visit moves, weighed from the build output: the shell, the entry
// chunk, what it imports at load, and their stylesheets and fonts, raw, because
// the service gzips only /preview JSON. A route's lazy chunk and the pictures a
// page imports (the 3D scenes' engine and stills) load when that route opens, so
// they are not a first visit. Needs a build, so it runs apart from `pnpm test`:
// `just frontend-weight`.

const DIST = path.join(fileURLToPath(import.meta.url), "../../../dist")
// KiB, set just above the 645 the build weighed on 2026-12-20.
const BUDGET_KIB = 700

interface ManifestChunk {
  file: string
  isEntry?: boolean
  imports?: string[]
  css?: string[]
}

const overBudget = (bytes: number[]) => bytes.reduce((a, b) => a + b, 0) > BUDGET_KIB * 1024

const read = (name: string) => readFileSync(path.join(DIST, name))

const firstVisit = (): string[] => {
  const manifest: Record<string, ManifestChunk> = JSON.parse(read(".vite/manifest.json").toString("utf8"))
  const files = new Set<string>(["index.html"])
  const seen = new Set<string>()
  const walk = (key: string) => {
    if (seen.has(key)) return
    seen.add(key)
    const chunk = manifest[key]
    files.add(chunk.file)
    for (const f of chunk.css ?? []) files.add(f)
    for (const dep of chunk.imports ?? []) walk(dep)
  }
  for (const key of Object.keys(manifest)) if (manifest[key].isEntry) walk(key)
  // Fonts and pictures a stylesheet names are fetched with it.
  for (const name of [...files].filter((f) => f.endsWith(".css"))) {
    for (const m of read(name).toString("utf8").matchAll(/url\(\/?(assets\/[^)"']+)\)/g)) files.add(m[1])
  }
  return [...files]
}

const shipped = () => firstVisit().map((name) => ({ name, bytes: read(name).byteLength }))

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

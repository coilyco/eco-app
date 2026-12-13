// @vitest-environment node
/// <reference types="node" />
import { existsSync, readFileSync } from "node:fs"
import { createContext, runInContext } from "node:vm"
import { beforeEach, describe, expect, it } from "vitest"

const root = new URL("../../", import.meta.url)
const source = readFileSync(new URL("public/sw.js", root), "utf8")
const origin = "https://eco.test"
const SHELL_HTML =
  '<script src="/assets/a.js"></script><link href="/assets/a.css">'
const FILES: Record<string, [string, string]> = {
  "/": [SHELL_HTML, "text/html"],
  "/assets/a.js": ["js", "text/javascript"],
  "/assets/a.css": ["src:url(/assets/f.woff2)", "text/css"],
  "/assets/f.woff2": ["font", "font/woff2"],
}

type Ask = string | { url: string }
type Event = {
  request?: { method: string; url: string; mode: string }
  respondWith?: (p: Promise<Response>) => void
  waitUntil: (p: Promise<unknown>) => void
}
type Listener = (event: Event) => void
type Icon = { src: string; sizes: string; purpose?: string }
const pathOf = (ask: Ask) =>
  new URL(typeof ask === "string" ? ask : ask.url, origin).pathname

let online = true
let missing = new Set<string>()
let stores: Map<string, Map<string, Response>>
let listeners: Record<string, Listener>

async function network(ask: Ask) {
  if (!online) throw new TypeError("offline")
  const path = pathOf(ask)
  if (missing.has(path)) return new Response("", { status: 404 })
  const [body, type] = FILES[path] ?? ["ok", "text/plain"]
  return new Response(body, { headers: { "content-type": type } })
}

const cacheNamed = (name: string) => {
  const store = stores.get(name) ?? new Map<string, Response>()
  stores.set(name, store)
  const put = async (ask: Ask, response: Response) => {
    store.set(pathOf(ask), response)
  }
  return {
    put,
    match: async (ask: Ask) => store.get(pathOf(ask))?.clone(),
    keys: async () => [...store.keys()].map((p) => ({ url: origin + p })),
    delete: async (ask: Ask) => store.delete(pathOf(ask)),
    addAll: async (urls: string[]) => {
      for (const url of urls) await put(url, await network(url))
    },
  }
}

beforeEach(() => {
  online = true
  missing = new Set()
  stores = new Map()
  listeners = {}
  const self = {
    location: { origin },
    skipWaiting() {},
    clients: { claim: async () => {} },
    addEventListener: (kind: string, run: Listener) => {
      listeners[kind] = run
    },
  }
  const caches = {
    open: async (name: string) => cacheNamed(name),
    keys: async () => [...stores.keys()],
    delete: async (name: string) => stores.delete(name),
  }
  const globals = { self, caches, fetch: network, URL, setTimeout }
  runInContext(source, createContext(globals))
})

async function install() {
  let done: Promise<unknown> = Promise.resolve()
  listeners.install({ waitUntil: (p: Promise<unknown>) => (done = p) })
  await done
}

// Returns the worker's answer, or null when it left the request alone.
async function ask(path: string, mode = "cors") {
  let answer: Promise<Response> | null = null
  const waits: Promise<unknown>[] = []
  listeners.fetch({
    request: { method: "GET", url: origin + path, mode },
    respondWith: (p: Promise<Response>) => (answer = p),
    waitUntil: (p: Promise<unknown>) => waits.push(p),
  })
  const response = answer ? await (answer as Promise<Response>) : null
  await Promise.all(waits)
  return response
}

describe("the offline shell", () => {
  it.each([
    "/preview.json",
    "/preview/get_trades.json?limit=0",
    "/preview-map.json",
    "/jobs/api/v1/jobs",
    "/replay/api/v1/meta",
    "/page-auth",
    "/auth/discord/login",
    "/mcp/",
  ])("leaves %s to the network, so no saved copy can stand in", async (path) => {
    await install()
    expect(await ask(path)).toBeNull()
  })

  it("opens any app page offline, scripts, styles and fonts included", async () => {
    await install()
    online = false
    const page = await ask("/item?name=Iron", "navigate")
    expect(await page!.text()).toBe(SHELL_HTML)
    for (const file of ["/assets/a.js", "/assets/a.css", "/assets/f.woff2"]) {
      expect((await ask(file))!.ok).toBe(true)
    }
  })

  it("keeps the old shell when a new one names a file it cannot save", async () => {
    await install()
    FILES["/"] = ['<script src="/assets/b.js"></script>', "text/html"]
    missing.add("/assets/b.js")
    await ask("/", "navigate").catch(() => {})
    online = false
    expect(await (await ask("/", "navigate"))!.text()).toBe(SHELL_HTML)
    FILES["/"] = [SHELL_HTML, "text/html"]
  })

  it("points the manifest at icons that exist at the size it claims", () => {
    const manifest = JSON.parse(
      readFileSync(new URL("public/manifest.webmanifest", root), "utf8")
    )
    expect(manifest.display).toBe("standalone")
    const icons: Icon[] = manifest.icons
    const purposes = icons.map((i) => i.purpose ?? "any")
    expect(purposes).toContain("maskable")
    for (const icon of icons) {
      const file = new URL(`public${icon.src}`, root)
      expect(existsSync(file), icon.src).toBe(true)
      const png = readFileSync(file)
      expect(`${png.readUInt32BE(16)}x${png.readUInt32BE(20)}`).toBe(icon.sizes)
    }
  })
})

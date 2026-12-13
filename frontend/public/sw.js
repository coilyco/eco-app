// Offline app shell for the installed app. Prices and every other data read are
// never touched here, so none can be stale. docs/frontend/pwa.md.
const SHELL = "eco-shell-v1"
const ASSETS = "eco-assets-v1"
const MAX_ASSETS = 60
const SHELL_WAIT_MS = 3000
const STATIC = [
  "/favicon.ico",
  "/manifest.webmanifest",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
]
// Server surfaces a navigation can reach that are not the app.
const NOT_APP = ["/mcp", "/jobs/api", "/replay/api", "/preview", "/api/", "/page-auth", "/auth/", "/admin"]

const FONT = /url\(["']?(\/assets\/[^"')]+\.woff2)["']?\)/g
const LINKED = /(?:src|href)="(\/assets\/[^"]+)"/g

async function keep(assets, url) {
  const saved = await assets.match(url)
  if (saved) return saved
  const response = await fetch(url)
  if (!response.ok) throw new Error(`${url} answered ${response.status}`)
  await assets.put(url, response.clone())
  return response
}

// The shell goes in last, once every file it names is saved, so a saved shell
// can never open to a blank screen.
async function saveShell(response) {
  const html = await response.clone().text()
  const linked = [...html.matchAll(LINKED)].map((hit) => hit[1])
  const assets = await caches.open(ASSETS)
  for (const url of linked) {
    const file = await keep(assets, url)
    if (!url.endsWith(".css")) continue
    const css = await file.clone().text()
    for (const [, font] of css.matchAll(FONT)) await keep(assets, font)
  }
  await (await caches.open(SHELL)).put("/", response)
  const held = await assets.keys()
  const spare = held.filter((r) => !linked.includes(new URL(r.url).pathname))
  for (const old of spare.slice(0, Math.max(0, held.length - MAX_ASSETS))) {
    await assets.delete(old)
  }
}

async function install() {
  const response = await fetch("/", { cache: "no-cache" })
  if (!response.ok) throw new Error(`/ answered ${response.status}`)
  await (await caches.open(SHELL)).addAll(STATIC)
  await saveShell(response)
}

async function openApp(event) {
  const saved = await (await caches.open(SHELL)).match("/")
  const network = fetch(event.request)
  event.waitUntil(
    network
      .then((response) => {
        const type = response.headers.get("content-type") ?? ""
        if (response.ok && !response.redirected && type.includes("text/html")) {
          return saveShell(response.clone())
        }
      })
      .catch(() => {})
  )
  if (!saved) return network
  const slow = new Promise((done) => setTimeout(done, SHELL_WAIT_MS, saved))
  return Promise.race([
    network.then((response) => (response.status >= 500 ? saved : response)),
    slow,
  ]).catch(() => saved)
}

async function savedFirst(request) {
  const assets = await caches.open(ASSETS)
  const saved = await assets.match(request)
  if (saved) return saved
  const response = await fetch(request)
  if (response.status === 200) await assets.put(request, response.clone())
  return response
}

async function networkThenSaved(request) {
  try {
    return await fetch(request)
  } catch (error) {
    const saved = await (await caches.open(SHELL)).match(request)
    if (saved) return saved
    throw error
  }
}

function isAppPage(path) {
  if (NOT_APP.some((prefix) => path.startsWith(prefix))) return false
  return !path.slice(path.lastIndexOf("/") + 1).includes(".")
}

self.addEventListener("install", (event) => {
  self.skipWaiting()
  event.waitUntil(install())
})

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      for (const name of await caches.keys()) {
        if (name.startsWith("eco-") && name !== SHELL && name !== ASSETS) {
          await caches.delete(name)
        }
      }
      await self.clients.claim()
    })()
  )
})

self.addEventListener("fetch", (event) => {
  const { request } = event
  if (request.method !== "GET") return
  const url = new URL(request.url)
  if (url.origin !== self.location.origin) return
  if (url.pathname.startsWith("/assets/")) {
    event.respondWith(savedFirst(request))
  } else if (request.mode === "navigate" && isAppPage(url.pathname)) {
    event.respondWith(openApp(event))
  } else if (STATIC.includes(url.pathname)) {
    event.respondWith(networkThenSaved(request))
  }
  // Anything else, data included, goes to the network as if no worker existed.
})

import "@testing-library/jest-dom/vitest"
import { afterEach } from "vitest"
import { looseText } from "./looseText"

// Every page state any test renders is held to the card rule (COI-4785), so a
// loaded, empty or error state is checked wherever a test already reaches it.
const loose = new Set<string>()

if (typeof document !== "undefined") {
  new MutationObserver(() => looseText(document.body).forEach((hit) => loose.add(hit))).observe(document, {
    childList: true,
    subtree: true,
    characterData: true,
  })
}

afterEach(() => {
  const hits = [...loose]
  loose.clear()
  if (hits.length) throw new Error(`On the plain background, not in a Card:\n${hits.join("\n")}`)
})

function createMemoryStorage(): Storage {
  const values = new Map<string, string>()

  return {
    get length() {
      return values.size
    },
    clear() {
      values.clear()
    },
    getItem(key) {
      return values.get(key) ?? null
    },
    key(index) {
      return Array.from(values.keys())[index] ?? null
    },
    removeItem(key) {
      values.delete(key)
    },
    setItem(key, value) {
      values.set(key, String(value))
    },
  }
}

// A test that opts into the node environment (scripts/og-cards.test.mjs) has no window.
let hasLocalStorage = typeof window === "undefined"
try {
  hasLocalStorage ||= typeof window.localStorage?.getItem === "function"
} catch {
  hasLocalStorage = false
}

if (!hasLocalStorage) {
  Object.defineProperty(window, "localStorage", {
    configurable: true,
    value: createMemoryStorage(),
  })
}

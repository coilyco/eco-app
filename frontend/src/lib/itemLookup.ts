// Turns a search box's words into a destination (COI-4518). Item words are
// resolved by price_by_stage, the same resolver the MCP tool uses, so the site
// and a Discord answer cannot disagree about what "au3" or "iron" means.

import { buildCatalog, findItem, findTag, stripAsking, suggest, type Catalog, type CatalogItem, type SearchHit } from "./itemSearch"
import { fetchRecipeIndex } from "./recipesApi"
import { request } from "./reach"

export interface Resolved {
  resolved: string | null
  itemId?: string | null
  candidates?: string[]
  note?: string | null
}

export type Resolver = (words: string, signal?: AbortSignal) => Promise<Resolved>

export const resolveWords: Resolver = async (words, signal) => {
  const resp = await request(`/preview/price_by_stage.json?item=${encodeURIComponent(words)}`, { signal })
  if (!resp.ok) throw new Error(`price lookup failed: HTTP ${resp.status}`)
  return (await resp.json()) as Resolved
}

let cached: Promise<Catalog> | null = null

/** The whole catalog, fetched once per tab and only when a search needs it. */
export function loadCatalog(): Promise<Catalog> {
  if (!cached) {
    cached = fetchRecipeIndex().then(buildCatalog)
    // A failed load is asked again next time rather than remembered.
    cached.catch(() => {
      cached = null
    })
  }
  return cached
}

export function resetCatalog(): void {
  cached = null
}

export interface Lookup {
  /** The words the answer is about, once the asking words are gone. */
  words: string
  /** One page answers the question, so go there. */
  go: SearchHit | null
  /** Otherwise these are the choices, best first. */
  choices: SearchHit[]
  note: string | null
  /** The resolver did not answer, so only exact names and tags were tried. */
  resolverDown: boolean
}

// A norms-only item has no id on the payload. The game's class name is the
// display name without its spaces, which is what the item page keys on.
function asItem(catalog: Catalog | null, name: string, id?: string | null): CatalogItem {
  return (catalog && findItem(catalog, name)) ?? { id: id ?? `${name.replace(/[^A-Za-z0-9]/g, "")}Item`, name }
}

export async function lookUp(
  query: string,
  catalog: Catalog | null,
  resolver: Resolver = resolveWords,
  signal?: AbortSignal,
): Promise<Lookup> {
  const raw = query.trim()
  const { text, wantsTag } = stripAsking(raw)
  const words = text || raw
  const phrases = [...new Set([raw, words])].filter(Boolean)
  const tag = catalog ? (phrases.map((p) => findTag(catalog, p)).find(Boolean) ?? null) : null

  let item: CatalogItem | null = catalog ? (phrases.map((p) => findItem(catalog, p)).find(Boolean) ?? null) : null
  let note: string | null = null
  let named: string[] = []
  let resolverDown = false
  if (!item) {
    try {
      for (const phrase of phrases) {
        const answer = await resolver(phrase, signal)
        if (answer.resolved) {
          item = asItem(catalog, answer.resolved, answer.itemId)
          note = null
          named = []
          break
        }
        note = answer.note ?? note
        named = answer.candidates?.length ? answer.candidates : named
      }
    } catch (err) {
      if (signal?.aborted) throw err
      resolverDown = true
    }
  }

  const done = (go: SearchHit | null, choices: SearchHit[] = []): Lookup => ({ words, go, choices, note, resolverDown })

  if (tag && (wantsTag || !item)) return done({ kind: "tag", tag })
  // "hewn log" is an item and a tag, and only the player knows which they meant.
  if (tag && item) {
    return done(null, [
      { kind: "item", item },
      { kind: "tag", tag },
    ])
  }
  if (item) return done({ kind: "item", item })

  const fromResolver: SearchHit[] = named.map((name) => ({ kind: "item", item: asItem(catalog, name) }))
  return done(null, fromResolver.length ? fromResolver : catalog ? suggest(catalog, words, 24) : [])
}

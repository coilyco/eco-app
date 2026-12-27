// Turns a search box's words into a destination. The words are resolved by
// price_by_stage, the same resolver the MCP tool uses, so the site and a Discord
// answer cannot disagree about what "au3", "iron" or "wood log" means. Items, tags
// and asking words are all its business (COI-4522).

import { buildCatalog, findItem, stripAsking, suggest, tagById, type Catalog, type CatalogItem, type CatalogTag, type SearchHit } from "./itemSearch"
import { fetchRecipeIndex } from "./recipesApi"
import { request } from "./reach"

export interface Resolved {
  resolved: string | null
  itemId?: string | null
  candidates?: string[]
  note?: string | null
  /** The words name a tag. Its members and prices ride on the same answer. */
  kind?: "tag"
  tag?: string
  tagName?: string
  /** The words name an item and also a tag, so only the player knows which they meant. */
  alsoTag?: { tag: string; name: string }
}

export type Resolver = (words: string, signal?: AbortSignal) => Promise<Resolved>

export const resolveWords: Resolver = async (words, signal) => {
  const resp = await request(`/preview/price_by_stage.json?item=${encodeURIComponent(words)}`, { signal })
  if (!resp.ok) throw new Error(`price lookup failed: HTTP ${resp.status}`)
  return (await resp.json()) as Resolved
}

let cached: Promise<Catalog> | null = null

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
  words: string
  go: SearchHit | null
  choices: SearchHit[]
  note: string | null
  resolverDown: boolean
}

// A norms-only item has no id on the payload. The game's class name is the
// display name without its spaces, which is what the item page keys on.
function asItem(catalog: Catalog | null, name: string, id?: string | null): CatalogItem {
  return (catalog && findItem(catalog, name)) ?? { id: id ?? `${name.replace(/[^A-Za-z0-9]/g, "")}Item`, name }
}

// The catalog holds the members, so a tag the answer names is read from it when it loaded.
function asTag(catalog: Catalog | null, tag: string, name: string): CatalogTag {
  return (catalog && tagById(catalog, tag)) ?? { tag, name, aliases: [], members: [] }
}

export async function lookUp(
  query: string,
  catalog: Catalog | null,
  resolver: Resolver = resolveWords,
  signal?: AbortSignal,
): Promise<Lookup> {
  const raw = query.trim()
  // Only the typed-ahead suggestions still read the words themselves.
  const words = stripAsking(raw).text || raw
  const done = (go: SearchHit | null, choices: SearchHit[] = [], note: string | null = null, resolverDown = false): Lookup => ({
    words,
    go,
    choices,
    note,
    resolverDown,
  })

  let answer: Resolved
  try {
    answer = await resolver(raw, signal)
  } catch (err) {
    if (signal?.aborted) throw err
    return done(null, catalog ? suggest(catalog, words, 24) : [], null, true)
  }

  if (answer.kind === "tag" && answer.tag) {
    return done({ kind: "tag", tag: asTag(catalog, answer.tag, answer.tagName ?? answer.tag) })
  }
  if (answer.resolved) {
    const item: SearchHit = { kind: "item", item: asItem(catalog, answer.resolved, answer.itemId) }
    if (!answer.alsoTag) return done(item)
    // "hewn log" is an item and a tag, and only the player knows which they meant.
    return done(null, [item, { kind: "tag", tag: asTag(catalog, answer.alsoTag.tag, answer.alsoTag.name) }])
  }

  const named: SearchHit[] = (answer.candidates ?? []).map((name) => ({ kind: "item", item: asItem(catalog, name) }))
  return done(null, named.length ? named : catalog ? suggest(catalog, words, 24) : [], answer.note ?? null)
}

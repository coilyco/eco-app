// What the site's one search box knows (COI-4518): every item and tag in the
// recipe graph the server serves, mods included, traded this cycle or not.
//
// This is deliberately not a second item parser. Plurals, shorthand such as au3,
// bare metals and aliases belong to price_by_stage's resolver (lib/itemLookup.ts).
// What lives here is what that resolver has no notion of: tags, and filtering a
// list of names as someone types.

import { itemPageHref, itemPageId } from "./itemPage"
import type { RecipeIndex } from "./recipesApi"

export interface CatalogItem {
  id: string
  name: string
}

export interface CatalogTag {
  /** The game's tag id, such as `Wood` or `HewnLog`. */
  tag: string
  name: string
  /** What players call it beside its name: "wood log" for Wood. */
  aliases: string[]
  members: CatalogItem[]
}

export interface Catalog {
  items: CatalogItem[]
  tags: CatalogTag[]
}

export type SearchHit = { kind: "item"; item: CatalogItem } | { kind: "tag"; tag: CatalogTag }

export function tagHref(tag: string): string {
  return `/tag?id=${encodeURIComponent(tag)}`
}

export function hitHref(hit: SearchHit): string {
  return hit.kind === "tag" ? tagHref(hit.tag.tag) : itemPageHref(hit.item.id)
}

/** `HewnLog` reads "Hewn Log", and `Burnable Fuel` stays as it is. */
export function spacedName(id: string): string {
  return id.replace(/(?<=[a-z0-9])(?=[A-Z])/g, " ")
}

export function buildCatalog(index: RecipeIndex): Catalog {
  const names = new Map<string, string>()
  for (const r of index.recipes) {
    for (const c of [r.product, ...r.byproducts, ...r.ingredients]) {
      if (!c.isTag && !c.item.endsWith("Skill") && !names.has(c.item)) names.set(c.item, c.displayName)
    }
  }
  const nameOf = (id: string) => names.get(id) ?? spacedName(id.replace(/Item$/, ""))

  const tags: CatalogTag[] = []
  for (const [tag, ids] of Object.entries(index.tags)) {
    // Broad tags also list skills, placed objects and stacked blocks. A member is
    // an item if a recipe names it or its id says so.
    const members = [...new Set(ids.filter((id) => names.has(id) || id.endsWith("Item")))]
      .map((id) => ({ id, name: nameOf(id) }))
      .sort((a, b) => a.name.localeCompare(b.name))
    if (members.length === 0) continue
    for (const m of members) if (!names.has(m.id)) names.set(m.id, m.name)
    const name = spacedName(tag)
    tags.push({ tag, name, aliases: headAliases(name, members), members })
  }

  const items = [...names].map(([id, name]) => ({ id, name })).sort((a, b) => a.name.localeCompare(b.name))
  return { items, tags: tags.sort((a, b) => a.name.localeCompare(b.name)) }
}

// Wood's members are almost all "<kind> Log", so players call the tag "wood
// log". Derived from the members, so a mod's tag gets the same treatment.
function headAliases(name: string, members: CatalogItem[]): string[] {
  const counts = new Map<string, number>()
  for (const m of members) {
    const head = m.name.split(" ").pop() as string
    counts.set(head, (counts.get(head) ?? 0) + 1)
  }
  const [head, n] = [...counts].sort((a, b) => b[1] - a[1])[0]
  const already = name.toLowerCase().split(" ").includes(head.toLowerCase())
  return members.length > 1 && n * 2 > members.length && !already ? [`${name} ${head}`] : []
}

// Words that ask about a price rather than name a thing. Stripped from the two
// ends only, so a name that happens to hold one in the middle keeps it.
const ASKING = new Set(
  (
    "a an the my some any of for is are does do how much what whats i should can price prices " +
    "pricing priced cost costs value worth sell selling buy buying charge pay paying check " +
    "suggested usual reference find lookup go goes at to"
  ).split(" "),
)

export interface Phrase {
  text: string
  /** The words ended in "tag", so the player means the tag over a same-named item. */
  wantsTag: boolean
}

/** "how much is a wood log worth?" asks about "wood log". */
export function stripAsking(query: string): Phrase {
  const words = query.replace(/[?!.,"'’]/g, "").split(/\s+/).filter(Boolean)
  let wantsTag = false
  while (words.length) {
    const last = words[words.length - 1].toLowerCase()
    if (last === "tag") wantsTag = true
    else if (!ASKING.has(last)) break
    words.pop()
  }
  while (words.length && ASKING.has(words[0].toLowerCase())) words.shift()
  return { text: words.join(" "), wantsTag }
}

function key(text: string): string {
  return text.toLowerCase().replace(/[^a-z0-9]/g, "")
}

function singulars(text: string): string[] {
  const k = key(text)
  return [k, k.replace(/ies$/, "y"), k.replace(/es$/, ""), k.replace(/s$/, "")]
}

// URL ids get typed by hand, so "crop" means Crop (COI-4532). The exact spelling
// wins, so two ids differing only by case would each stay reachable.
function canonical<T>(all: T[], id: string, of: (x: T) => string): T | null {
  return all.find((x) => of(x) === id) ?? all.find((x) => of(x).toLowerCase() === id.toLowerCase()) ?? null
}

/** The game's id for what a URL says: "wheat" and "Wheat" both mean WheatItem. */
export function resolveId(ids: string[], typed: string): string | null {
  const low = typed.toLowerCase()
  return (
    ids.find((x) => x === typed) ??
    ids.find((x) => x === `${typed}Item`) ??
    ids.find((x) => x.toLowerCase() === low) ??
    ids.find((x) => x.toLowerCase() === `${low}item`) ??
    null
  )
}

export function tagById(catalog: Catalog, id: string): CatalogTag | null {
  return canonical(catalog.tags, id, (t) => t.tag)
}

export function canonicalItemPageId(catalog: Catalog, pageId: string): string | null {
  const hit = canonical(catalog.items, pageId, (i) => itemPageId(i.id))
  return hit ? itemPageId(hit.id) : null
}

/** An item's tags, the narrowest first: "Grain" says more than "Product". */
export function tagsOfItem(catalog: Catalog, pageId: string): CatalogTag[] {
  return catalog.tags
    .filter((t) => t.members.some((m) => itemPageId(m.id) === pageId))
    .sort((a, b) => a.members.length - b.members.length || a.name.localeCompare(b.name))
}

export function findTag(catalog: Catalog, text: string): CatalogTag | null {
  const forms = singulars(text)
  // A tag's own name outranks another tag's derived alias.
  for (const form of forms) {
    const hit = catalog.tags.find((t) => key(t.name) === form)
    if (hit) return hit
  }
  for (const form of forms) {
    const hit = catalog.tags.find((t) => t.aliases.some((a) => key(a) === form))
    if (hit) return hit
  }
  return null
}

/** The item whose name or id is exactly these words. Anything looser is the resolver's job. */
export function findItem(catalog: Catalog, text: string): CatalogItem | null {
  const k = key(text)
  if (!k) return null
  return catalog.items.find((i) => key(i.name) === k || key(i.id) === k) ?? null
}

// Every typed word starts some word of the name, in any order.
function holds(label: string, words: string[]): boolean {
  const parts = label.toLowerCase().split(/[\s-]+/)
  return words.every((w) => parts.some((p) => p.startsWith(w)))
}

/** Names to offer while someone types, and what to show when nothing matches exactly. */
export function suggest(catalog: Catalog, query: string, limit = 8): SearchHit[] {
  const { text, wantsTag } = stripAsking(query)
  const words = text.toLowerCase().split(/\s+/).filter(Boolean)
  if (!words.length) return []
  const exact = key(text)
  const phrase = words.join(" ")
  const rank = (labels: string[]) =>
    labels.some((l) => key(l) === exact) ? 0 : labels.some((l) => l.toLowerCase().startsWith(phrase)) ? 1 : 2

  const hits: Array<{ hit: SearchHit; rank: number; kind: number; name: string }> = []
  for (const tag of catalog.tags) {
    const labels = [tag.name, ...tag.aliases]
    if (labels.some((l) => holds(l, words))) {
      hits.push({ hit: { kind: "tag", tag }, rank: rank(labels), kind: wantsTag ? 0 : 1, name: tag.name })
    }
  }
  for (const item of catalog.items) {
    if (holds(item.name, words)) {
      hits.push({ hit: { kind: "item", item }, rank: rank([item.name]), kind: wantsTag ? 1 : 0, name: item.name })
    }
  }
  return hits
    .sort((a, b) => a.rank - b.rank || a.kind - b.kind || a.name.length - b.name.length || a.name.localeCompare(b.name))
    .slice(0, limit)
    .map((h) => h.hit)
}

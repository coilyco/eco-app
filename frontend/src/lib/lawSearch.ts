// Plain-word search over the law catalog, run in the browser over /preview/laws.json (COI-5676).
// Echo's /law find (its law widget page in the sirens-echo repo) runs Postgres full-text with a model-written synonym layer.
// That is not cheap to share, so this keeps its goal: player words ("stop people cutting trees near town") land on editor words (Prevent, Chop Tree, District).

import type { CatalogLaw } from "./lawsApi"

const STOP = new Set(
  "a an and any are at be by can for from have i in is it law laws me my near no of on or our people player players some that the their them they this to we who with".split(
    " ",
  ),
)

// Player word -> the words the catalog uses for it. A word always matches itself too.
const SYNONYMS: Record<string, string[]> = {
  stop: ["prevent"],
  ban: ["prevent"],
  block: ["prevent"],
  forbid: ["prevent"],
  illegal: ["prevent"],
  protect: ["prevent"],
  cut: ["fell", "chop"],
  chop: ["fell"],
  fell: ["chop"],
  log: ["chop", "tree"],
  town: ["district"],
  city: ["district"],
  zone: ["district"],
  area: ["district"],
  allow: ["ignore", "auth"],
  let: ["ignore", "auth"],
  reward: ["pay"],
  wage: ["pay"],
  salary: ["pay"],
  subsidy: ["pay"],
  fee: ["tax"],
  toll: ["tax"],
  charge: ["tax"],
  hunt: ["harvest"],
  mine: ["dig"],
  dig: ["mine"],
  build: ["construct", "place"],
  shop: ["store", "trade"],
  sell: ["trade"],
  buy: ["trade"],
  money: ["currency", "pay"],
  newcomer: ["new", "citizen"],
  chest: ["inventory"],
  storage: ["inventory"],
  container: ["inventory"],
  steal: ["inventory"],
  take: ["inventory"],
}

const WEIGHTS: Array<[keyof Fields, number]> = [
  ["title", 4],
  ["kinds", 3],
  ["trigger", 3],
  ["key", 2],
  ["effect", 2],
  ["condition", 1],
  ["variations", 1],
  ["lawText", 1],
]

interface Fields {
  title: string[]
  kinds: string[]
  trigger: string[]
  key: string[]
  effect: string[]
  condition: string[]
  variations: string[]
  lawText: string[]
}

export function stem(word: string): string {
  let w = word.toLowerCase()
  if (w.length > 5 && w.endsWith("ing")) {
    w = w.slice(0, -3)
    if (w.length > 3 && w[w.length - 1] === w[w.length - 2]) w = w.slice(0, -1)
  } else if (w.length > 4 && w.endsWith("ies")) w = `${w.slice(0, -3)}y`
  else if (w.length > 4 && /(x|ch|sh)es$/.test(w)) w = w.slice(0, -2)
  else if (w.length > 3 && w.endsWith("s") && !w.endsWith("ss")) w = w.slice(0, -1)
  return w
}

export function words(text: string): string[] {
  return text
    .toLowerCase()
    .split(/[^a-z0-9]+/)
    .filter((w) => w && !STOP.has(w))
    .map(stem)
}

function fieldsOf(law: CatalogLaw): Fields {
  const join = (xs: string[]) => words(xs.join(" "))
  return {
    title: words(law.title),
    kinds: join(law.kinds),
    trigger: join(law.trigger),
    key: words(law.key),
    effect: join(law.effect),
    condition: join(law.condition),
    variations: join(law.variations),
    lawText: words(law.lawText),
  }
}

function matches(token: string, alternatives: string[]): boolean {
  return alternatives.some(
    (alt) => token === alt || (alt.length >= 4 && token.startsWith(alt)) || (token.length >= 4 && alt.startsWith(token)),
  )
}

// Laws matching at least half the query words, the most first, then the strongest match, then catalog rank.
// An empty query keeps the catalog order.
export function searchLaws(laws: CatalogLaw[], query: string): CatalogLaw[] {
  const terms = words(query).map((w) => ({ own: [w], related: (SYNONYMS[w] ?? []).map(stem) }))
  if (terms.length === 0) return laws
  const scored = laws.map((law) => {
    const fields = fieldsOf(law)
    let hit = 0
    let score = 0
    for (const { own, related } of terms) {
      let best = 0
      for (const [field, weight] of WEIGHTS) {
        // The player's own word outranks a word it stands in for, so "toll" finds the toll law first.
        if (weight > best && fields[field].some((t) => matches(t, own))) best = weight
        else if (weight * 0.75 > best && fields[field].some((t) => matches(t, related))) best = weight * 0.75
      }
      if (best) hit += 1
      score += best
    }
    return { law, hit, score }
  })
  // A law that shares one word of a long description ("town") is noise, so it must meet half of them.
  const needed = Math.ceil(terms.length / 2)
  return scored
    .filter((s) => s.score > 0 && s.hit >= needed)
    .sort((a, b) => b.hit - a.hit || b.score - a.score || (a.law.rank ?? 1e6) - (b.law.rank ?? 1e6))
    .map((s) => s.law)
}

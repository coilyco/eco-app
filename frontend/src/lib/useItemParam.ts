import { useLocation, useSearchParams } from "react-router-dom"
import { loadCatalog } from "./itemLookup"
import { resolveId } from "./itemSearch"
import { useFreshData } from "./useFreshData"

/**
 * A URL's item name, typed any way (COI-4532). `redirect` is the same URL with
 * the game's id in it, and `name` is what to call the item on screen.
 */
export function useItemParam(key = "item"): { name: string | null; redirect: string | null } {
  const [params] = useSearchParams()
  const { pathname, hash } = useLocation()
  const typed = params.get(key) ?? ""
  const catalog = useFreshData("recipes", () => (typed ? loadCatalog() : Promise.resolve(null)), [!!typed]).data
  const id = catalog && typed ? resolveId(catalog.items.map((i) => i.id).concat(catalog.tags.map((t) => t.tag)), typed) : null
  if (!id) return { name: null, redirect: null }

  const name = catalog?.items.find((i) => i.id === id)?.name ?? catalog?.tags.find((t) => t.tag === id)?.name ?? null
  if (id === typed) return { name, redirect: null }
  const next = new URLSearchParams(params)
  next.set(key, id)
  return { name, redirect: `${pathname}?${next.toString()}${hash}` }
}

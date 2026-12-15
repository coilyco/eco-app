// Typed client for the recipe bill-of-materials plane, mirroring `/preview/recipes.json` (the `RecipeIndex` DTO from `eco_mcp_app/recipes.py`, the vendored Eco Gnome recipe graph).
import { fetchJsonOrNull } from "./api"
import type { PriceNorm } from "./priceNorm"
import { request } from "./reach"

// ONE static bundled payload, no `?server=`, no per-id endpoint: the list and the detail fetch the same URL, the browser caches it, and the detail resolves one recipe client-side by `name`.

// One ingredient / product / byproduct entry. `item` is the Eco id
// (`ShaleItem`) or a tag name (`Wood`) when `isTag`; `displayName` is Eco
// Gnome's real en-US name, already prettified server-side.
export interface RecipeComponent {
  item: string
  displayName: string
  quantity: number
  isTag: boolean
}

export interface RecipeSkill {
  name: string
  level: number
}

export interface Recipe {
  name: string
  displayName: string
  product: RecipeComponent
  ingredients: RecipeComponent[]
  byproducts: RecipeComponent[]
  station: string
  stationDisplayName: string
  skill: RecipeSkill | null
  laborCost: number
  craftMinutes: number
  // Null in the vanilla seed: the tier is derived by the cost engine, not carried by the Eco Gnome export. The list page shows a tier facet only once real values land.
  tableTierRequired: number | null
  variants: string[]
  family: string
  isDefault: boolean
  isBlueprint: boolean
}

export interface RecipeSkillTalent {
  name: string
  displayName: string
  description: string
  level: number
  maxLevel: number
}

// A skill/profession definition. Root profession rows have `profession: null`;
// specialty rows point back to that root and carry their level-gated talents.
export interface RecipeSkillDef {
  name: string
  displayName: string
  profession: string | null
  maxLevel: number
  // The AutoGen graph the server now ships carries no talents, so this is
  // absent on live data. Treat a missing list as "none recorded".
  talents?: RecipeSkillTalent[]
}

export interface RecipeCounts {
  recipes: number
  skills: number
  tags: number
  products: number
  stations: number
}

export interface RecipeIndex {
  fetchedAtISO: string
  source: string
  version: number
  counts: RecipeCounts
  recipes: Recipe[]
  // product item id -> recipe names that produce it. Powers the "other ways to make this" cross-link.
  byProduct: Record<string, string[]>
  bySkill: Record<string, string[]>
  byStation: Record<string, string[]>
  skills: RecipeSkillDef[]
  tags: Record<string, string[]>
  warnings: string[]
}

export interface RecipeCostIngredient {
  norm?: PriceNorm | null
  item: string
  displayName: string
  quantity: number
  isTag: boolean
  unitCost: number | null
  source: string
  subtotal: number | null
}

export interface RecipeCost {
  norm?: PriceNorm | null
  recipe: string
  product: string
  yield: number
  perUnitCost: number | null
  totalCost: number | null
  ingredientCost: number | null
  laborCost: number
  timeCost: number
  laborCalories: number
  craftMinutes: number
  complete: boolean
  unpricedInputs: string[]
  ingredients: RecipeCostIngredient[]
}

export interface RecipeIndexWithCost extends RecipeIndex {
  costParams?: {
    caloriePrice: number
    minutePrice: number
  }
  recipes: Array<Recipe & { cost?: RecipeCost }>
}

async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const resp = await request(path, { signal })
  if (!resp.ok) {
    throw new Error(`recipe index fetch failed: HTTP ${resp.status}`)
  }
  return (await resp.json()) as T
}

export async function fetchRecipeIndex(signal?: AbortSignal): Promise<RecipeIndex> {
  // limit=0 asks for the whole graph. Without it the endpoint returns the MCP
  // client's 25-recipe slice (wave3_routes.py), which is not the index.
  return await getJson<RecipeIndex>("/preview/recipes.json?limit=0", signal)
}

// One item's recipes only. The whole graph is 1.2 MB uncompressed,
// too heavy for the most-linked page on the site. The service resolves the id or
// the suffix-less page id (`AcornPowder` -> `AcornPowderItem`) itself.
export async function fetchRecipesForProduct(product: string, signal?: AbortSignal): Promise<RecipeIndex> {
  return await getJson<RecipeIndex>(
    `/preview/recipes.json?limit=0&product=${encodeURIComponent(product)}`,
    signal,
  )
}

export async function fetchRecipeIndexWithCost(
  signal?: AbortSignal,
): Promise<RecipeIndexWithCost | null> {
  const body = await fetchJsonOrNull<RecipeIndexWithCost>("/preview/recipes.json?cost=1&limit=0", signal)
  if (!body || !Array.isArray(body.recipes)) return null
  return body
}

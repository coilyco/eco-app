import type { Recipe } from "./recipesApi"

// A typed word means "show me how to make this" before "show me what takes it"
// (COI-4723): alphabetically, the Iron Bar recipe sat at row 42 under its own
// name, and Smelt Iron, which makes it, never showed at all.

/** Lower sorts first: the recipe named so, then one making it, then near names. Null is no match on either. */
function makesRank(recipe: Recipe, needle: string): number | null {
  const name = recipe.displayName.toLowerCase()
  const made = recipe.product.displayName.toLowerCase()
  if (name === needle) return 0
  if (made === needle) return 1
  if (name.startsWith(needle) || made.startsWith(needle)) return 2
  if (name.includes(needle) || made.includes(needle)) return 3
  return null
}

/** `makes` holds the recipes named for or producing the word, `uses` those that only take it in. */
export function searchRecipes(recipes: Recipe[], query: string): { makes: Recipe[]; uses: Recipe[] } {
  const needle = query.trim().toLowerCase()
  if (!needle) return { makes: recipes, uses: [] }
  const ranked: Array<[number, Recipe]> = []
  const uses: Recipe[] = []
  for (const recipe of recipes) {
    const rank = makesRank(recipe, needle)
    if (rank !== null) ranked.push([rank, recipe])
    else if (recipe.ingredients.some((i) => i.displayName.toLowerCase().includes(needle))) uses.push(recipe)
  }
  // Sorting is stable, so each rank keeps the list's own alphabetical order.
  return { makes: ranked.sort((a, b) => a[0] - b[0]).map(([, recipe]) => recipe), uses }
}

// Typed client for `/preview/balance.json`, the `balance_payload` DTO from
// eco_mcp_app/balance.py: server settings and recipes against the base game.
import { request } from "./reach"

export type SettingValue = string | number | boolean | null

export interface SettingChange {
  setting: string
  vanilla: SettingValue
  ours: SettingValue
}

export interface SettingsFile {
  file: string
  changes: SettingChange[]
}

export interface BalanceSettings {
  available: boolean
  source: { commit: string; committedAt: string } | null
  files: SettingsFile[]
}

export interface BalancePart {
  item: string
  displayName: string
  quantity: number
  isTag: boolean
}

export interface RecipeSide {
  ingredients: BalancePart[]
  product: BalancePart
  byproducts: BalancePart[]
  laborCost: number
  craftMinutes: number
  skill: { name: string; level: number } | null
}

export type RecipeField = "ingredients" | "product" | "byproducts" | "laborCost" | "craftMinutes" | "skill"

export interface RecipeChange {
  recipe: string
  displayName: string
  mod: string
  // What `vanilla` is: the base game's file, or the mod as first committed.
  baseline: "base game" | "as imported"
  vanilla: RecipeSide
  ours: RecipeSide
  fields: RecipeField[]
  // Changes in this row that no tag group took. 0 means the row is fully inside groups.
  left: number
}

// One change shared by two or more recipes of a tag (COI-6370), computed in balance_groups.py.
export interface RecipeGroup {
  mod: string
  baseline: "base game" | "as imported"
  // The recipe tag the members share, and how many base game recipes it has (null when unknown).
  tag: string
  tagRecipes: number | null
  field: RecipeField
  // Set when every member changed this exact item. Empty for labor, time and skill.
  item: string
  itemName: string
  // Set when members changed different items that share this item tag.
  itemTag: string | null
  change: { type: "x" | "added" | "removed" | "to"; value: number | string }
  recipes: string[]
}

export interface BalanceRecipes {
  available: boolean
  source: { commit: string; committedAt: string } | null
  recipes: RecipeChange[]
  groups: RecipeGroup[]
}

export interface BalancePayload {
  settings: BalanceSettings
  recipes: BalanceRecipes
}

export async function fetchBalance(signal?: AbortSignal): Promise<BalancePayload> {
  const resp = await request("/preview/balance.json", { signal })
  if (!resp.ok) throw new Error(`balance fetch failed: HTTP ${resp.status}`)
  return (await resp.json()) as BalancePayload
}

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
  change: "changed" | "new"
  vanilla: RecipeSide | null
  ours: RecipeSide
  fields: RecipeField[]
}

export interface BalanceRecipes {
  state: "current" | "stale"
  note: string | null
  exportedAtISO: string | null
  modAttribution?: boolean
  recipes: RecipeChange[]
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

// Typed client for `/preview/recipe-roi.json` (COI-4773), the `roi_payload` DTO
// from eco_mcp_app/recipe_roi.py. docs/recipe-roi.md.
import { request } from "./reach"

export type RoiVerdict = "positive" | "neutral" | "negative" | "unknown" | "skill"

export interface RoiLine {
  role: "product" | "byproduct" | "ingredient"
  item: string
  displayName: string
  isTag: boolean
  /** The tag member the price came from, or the item itself. */
  pricedAs: string | null
  quantity: number
  unitPrice: number | null
  subtotal: number | null
  /** This line's total at the low and high end of the item's usual trade band. */
  low: number | null
  high: number | null
  /** "iqr" when the band is the item's own trade spread, "fallback" for the +-25% thin-data band. */
  spread: "iqr" | "fallback" | null
}

export interface RecipeRoi {
  recipe: string
  displayName: string
  product: string
  productName: string
  mod: string
  lines: RoiLine[]
  unpriced: string[]
  laborCalories: number
  craftMinutes: number
  // Null whenever the verdict is unknown. An unknown is never shown as a number.
  outputValue: number | null
  inputCost: number | null
  net: number | null
  // Worst case to best case. A range that includes zero is neutral.
  netLow: number | null
  netHigh: number | null
  roiPct: number | null
  netOfLabor: number | null
  verdict: RoiVerdict
}

export interface RoiCoverage {
  total: number
  positive: number
  negative: number
  neutral: number
  unknown: number
  /** Skill books and scrolls: worth their unlock, never given a market verdict. */
  skill: number
}

export interface RoiModRow extends Omit<RoiCoverage, "total"> {
  mod: string
  recipes: number
  totalLoss: number
}

export interface RecipeRoiPayload {
  view: "recipeRoi"
  basis: string
  caveat: string
  source: string
  laborPrices: { caloriePrice: number; minutePrice: number }
  modAttribution: { available: boolean; note: string | null }
  coverage: RoiCoverage
  byMod: RoiModRow[]
  recipes: RecipeRoi[]
}

export interface RoiQuery {
  product?: string
  verdict?: RoiVerdict
  caloriePrice?: number
  minutePrice?: number
}

export function roiPath(q: RoiQuery = {}): string {
  const params = new URLSearchParams()
  if (q.product) params.set("product", q.product)
  if (q.verdict) params.set("verdict", q.verdict)
  if (q.caloriePrice) params.set("caloriePrice", String(q.caloriePrice))
  if (q.minutePrice) params.set("minutePrice", String(q.minutePrice))
  const qs = params.toString()
  return `/preview/recipe-roi.json${qs ? `?${qs}` : ""}`
}

export async function fetchRecipeRoi(q: RoiQuery, signal?: AbortSignal): Promise<RecipeRoiPayload> {
  const resp = await request(roiPath(q), { signal })
  if (!resp.ok) throw new Error(`recipe ROI fetch failed: HTTP ${resp.status}`)
  return (await resp.json()) as RecipeRoiPayload
}

// Glyph + label + colour, never colour alone (the dataviz rule the site follows).
export const VERDICTS: Record<RoiVerdict, { glyph: string; label: string; color: string }> = {
  positive: { glyph: "▲", label: "net positive", color: "var(--leaf)" },
  negative: { glyph: "▼", label: "net negative", color: "var(--meteor)" },
  neutral: { glyph: "▬", label: "neutral", color: "var(--ink-faint)" },
  unknown: { glyph: "?", label: "unknown", color: "var(--ink-faint)" },
  skill: { glyph: "◆", label: "not market-priced: skill unlock", color: "var(--ink-faint)" },
}

export function signedMoney(n: number, fmt: (n: number) => string): string {
  return `${n > 0 ? "+" : n < 0 ? "−" : ""}${fmt(Math.abs(n))}`
}

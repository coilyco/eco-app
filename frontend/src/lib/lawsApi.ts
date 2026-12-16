import { request } from "./reach"

export interface LawListing {
  key: string
  title: string
  sections: number
  summary: string
  terms: string[]
}

export interface LawSection {
  title: string
  note: string
  lines: string[]
}

export interface LawDetail {
  key: string
  title: string
  sections: LawSection[]
  terms: string[]
  text: string
  has_text: boolean
}

/** The card the server draws for a law, labelled in its own footer as rendered from the law file. */
export function lawCardUrl(key: string): string {
  return `/og/law.png?key=${encodeURIComponent(key)}`
}

export async function fetchLaws(signal?: AbortSignal): Promise<LawListing[]> {
  const response = await request("/api/laws", { signal })
  if (!response.ok) throw new Error(`laws fetch failed: HTTP ${response.status}`)
  return ((await response.json()) as { laws: LawListing[] }).laws
}

/** One law's full text, or null when the server has no such law. */
export async function fetchLaw(key: string, signal?: AbortSignal): Promise<LawDetail | null> {
  const response = await request(`/api/laws/${encodeURIComponent(key)}`, { signal })
  if (response.status === 404) return null
  if (!response.ok) throw new Error(`law fetch failed: HTTP ${response.status}`)
  return (await response.json()) as LawDetail
}

// Eco's /info strings carry Unity-style rich text and Eco's own UI markup:
// <color=green>, <style="Culture">, <icon name="Culture" type="nobg">, <b>.
// The web face wants plain text.
const ECO_MARKUP = /<\/?(?:color|style|icon|b|i|size|link)\b[^>]*>/gi

export function stripEcoMarkupInline(text: string): string {
  return text.replace(ECO_MARKUP, "")
}

export function stripEcoMarkup(text: string): string {
  return stripEcoMarkupInline(text).replace(/[ \t]+\n/g, "\n").trim()
}

// An unreported upstream field arrives as null and renders a dash, so "the server did not say" differs from a real zero.
export const UNREPORTED = "—"

const MONEY = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 })

// Only components/ItemPrice calls this, so every item price carries its norm (enforced by test/priceNorms.test.ts).
export function formatPrice(n: number): string {
  return MONEY.format(n)
}

// Any other money: spreads, totals, margins, rates and chart axis labels.
export function formatMoney(n: number): string {
  return MONEY.format(n)
}

export function formatDecimal(n: number): string {
  return MONEY.format(n)
}

export function formatCount(n: number | null | undefined): string {
  if (n === null || n === undefined || !Number.isFinite(n)) return UNREPORTED
  return new Intl.NumberFormat("en-US").format(Math.round(n))
}

// "2026-06-12T11:46:33.611416+00:00" -> "11:46 UTC"
export function formatFetchedAt(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ""
  const hh = String(d.getUTCHours()).padStart(2, "0")
  const mm = String(d.getUTCMinutes()).padStart(2, "0")
  return `${hh}:${mm} UTC`
}

// `Time` is in-game seconds (86400s per day, the species-CSV convention) and `latest` is the reference now. Clamped at 0 so clock skew never reads as the future.
export function formatRelativeTime(timeS: number, latest: number): string {
  const sec = Math.max(0, Math.round(latest - timeS))
  if (sec < 45) return "just now"
  const units: Array<[number, string]> = [
    [86400, "day"],
    [3600, "hour"],
    [60, "minute"],
  ]
  for (const [size, name] of units) {
    if (sec >= size) {
      const n = Math.round(sec / size)
      return `${n} ${name}${n === 1 ? "" : "s"} ago`
    }
  }
  return `${sec} seconds ago`
}

// No "ago" suffix, unlike formatRelative.
export function formatDuration(seconds: number): string {
  const sec = Math.max(0, Math.round(seconds))
  if (sec < 45) return "moments"
  const units: Array<[number, string]> = [
    [86400, "day"],
    [3600, "hour"],
    [60, "minute"],
  ]
  for (const [size, name] of units) {
    if (sec >= size) {
      const n = Math.round(sec / size)
      return `${n} ${name}${n === 1 ? "" : "s"}`
    }
  }
  return `${sec} seconds`
}

// /info `TimeSinceStart` is real seconds and one in-game day is 3600 of them (24 hours of 150s). Distinct from the 86400s day formatRelativeTime uses.
const WORLD_SECONDS_PER_DAY = 3600
const WORLD_HOURS_PER_DAY = 24

// Every place that names a day also names the hour. This is the /info world clock (3600s/day). Exporter CSV days count Time / 86400 and render through formatEventDay.
export function formatDayHour(timeSeconds: number): string {
  const t = Math.max(0, timeSeconds)
  const day = Math.floor(t / WORLD_SECONDS_PER_DAY)
  const withinDay = (t % WORLD_SECONDS_PER_DAY) / WORLD_SECONDS_PER_DAY
  const hour = Math.floor(withinDay * WORLD_HOURS_PER_DAY)
  return `day ${day}, ${hour}h`
}

// The gap is real elapsed time (TimeSinceStart counts real seconds), folded by real 60/3600/86400 units. Clamped at 0 so clock skew never reads as the future.
export function formatRelative(timeSeconds: number, nowSeconds: number): string {
  const sec = Math.max(0, Math.round(nowSeconds - timeSeconds))
  if (sec < 45) return "just now"
  const units: Array<[number, string]> = [
    [86400, "day"],
    [3600, "hour"],
    [60, "minute"],
  ]
  for (const [size, name] of units) {
    if (sec >= size) {
      const n = Math.round(sec / size)
      return `${n} ${name}${n === 1 ? "" : "s"} ago`
    }
  }
  return `${sec} seconds ago`
}

// Exporter days are pre-divided floats (Time / 86400). A raw "Day 3.5127" reads as a bug, so show the whole day and the clock time. Differs from formatDayHour, which folds 3600s/day.
export function formatEventDay(day: number | null | undefined): string {
  if (day == null || !Number.isFinite(day)) return "—"
  const whole = Math.floor(day)
  const minutesOfDay = Math.round((day - whole) * 24 * 60)
  // Rounding can push 23:59:30+ up to a full day — carry it so 3.9999 reads
  // "Day 4, 00:00", never "Day 3, 24:00".
  const dayNum = whole + Math.floor(minutesOfDay / (24 * 60))
  const rem = minutesOfDay % (24 * 60)
  const hh = String(Math.floor(rem / 60)).padStart(2, "0")
  const mm = String(rem % 60).padStart(2, "0")
  return `Day ${dayNum}, ${hh}:${mm}`
}

// "BunWulfRawMeatItem" -> "Bun Wulf Raw Meat", "OakSpecies" -> "Oak".
// Mirrors prettify_eco_name in eco_mcp_app/crafting.py, except the station
// suffix, which the service still leaves on stationDisplayName.
export function prettifyEcoName(raw: string): string {
  let base = raw
  // "Object" is the station class suffix: the game calls MillObject "Mill".
  for (const suffix of ["Item", "Species", "Object"]) {
    if (base.endsWith(suffix) && base.length > suffix.length) {
      base = base.slice(0, -suffix.length)
    }
  }
  return base.replace(/(?<!^)(?=[A-Z])/g, " ").trim() || raw
}

// The discord link arrives from the game server's /info payload, i.e. from
// outside this codebase. Only let real web URLs through to href.
export function safeHttpUrl(url: string | null | undefined): string | undefined {
  if (!url) return undefined
  try {
    const parsed = new URL(url)
    return parsed.protocol === "https:" || parsed.protocol === "http:"
      ? parsed.toString()
      : undefined
  } catch {
    return undefined
  }
}

// A 0-100 integer from days elapsed + remaining. Either side may be unreported, so there is no progress to draw.
export function meteorProgressPercent(
  daysRunning: number | null,
  daysUntilMeteor: number | null,
): number {
  if (daysRunning === null || daysUntilMeteor === null) return 0
  const total = daysRunning + daysUntilMeteor
  if (total <= 0) return 0
  return Math.min(100, Math.max(0, Math.round((daysRunning / total) * 100)))
}

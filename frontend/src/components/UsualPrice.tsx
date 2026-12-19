import { formatMoney } from "../lib/format"
import { isTypicalCycle, type PriceNorm } from "../lib/priceNorm"

// What an item usually goes for, from past cycles, or the plain words that no past cycle sold it.
// `compact` is for a table column: the bare number, with the unit only when it is not plain credits.
export default function UsualPrice({ norm, compact = false }: { norm: PriceNorm | null | undefined; compact?: boolean }) {
  if (norm?.referencePrice == null) return <span className="section-sub">{compact ? "none yet" : "no past sales yet"}</span>
  const typical = isTypicalCycle(norm)
  if (compact) return <>{formatMoney(norm.referencePrice)}{typical ? "" : ` ${norm.referenceCurrency ?? "credits"}`}</>
  return (
    <>
      {formatMoney(norm.referencePrice)} {typical ? "credits" : (norm.referenceCurrency ?? "credits")}
      {typical && <span className="section-sub"> · typical past cycle</span>}
    </>
  )
}

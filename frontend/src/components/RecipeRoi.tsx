import { Link } from "react-router-dom"
import ItemLink from "./ItemLink"
import { formatCount, formatDuration, formatMoney, prettifyEcoName } from "../lib/format"
import { recipeAnchor } from "../lib/itemPage"
import { signedMoney, VERDICTS, type RecipeRoi, type RoiLine } from "../lib/recipeRoiApi"

// A recipe's ROI at typical market prices (COI-4773). Flat, one craft deep:
// outputs at their reference price minus inputs at theirs. docs/recipe-roi.md.

export const ROI_BASIS = "at typical market prices (past cycles)"

export function VerdictTag({ roi }: { roi: Pick<RecipeRoi, "verdict"> }) {
  const v = VERDICTS[roi.verdict]
  return (
    <span className="verdict-tag" style={{ color: v.color }} data-testid="roi-verdict">
      <span aria-hidden="true">{v.glyph}</span> {v.label}
    </span>
  )
}

export function RoiNet({ roi }: { roi: RecipeRoi }) {
  if (roi.net == null) return <span className="section-sub">not priced</span>
  return (
    <>
      {signedMoney(roi.net, formatMoney)}
      {roi.netLow != null && roi.netHigh != null && (
        <span className="section-sub" data-testid="roi-range">
          {" "}
          ({signedMoney(roi.netLow, formatMoney)} to {signedMoney(roi.netHigh, formatMoney)})
        </span>
      )}
      {roi.roiPct != null && <span className="section-sub"> ({signedMoney(roi.roiPct, (n) => n.toFixed(1))}%)</span>}
    </>
  )
}

function LineRow({ line }: { line: RoiLine }) {
  const sign = line.role === "ingredient" ? "−" : "+"
  return (
    <tr data-testid="roi-line">
      <td>{line.role === "ingredient" ? "in" : line.role === "byproduct" ? "byproduct" : "makes"}</td>
      <td>
        {formatCount(line.quantity)}×{" "}
        {line.isTag ? (
          <>
            {line.displayName}{" "}
            <span className="section-sub">
              {line.pricedAs ? (
                <>
                  (cheapest:{" "}
                  <ItemLink className="linklike" item={line.pricedAs}>
                    {prettifyEcoName(line.pricedAs)}
                  </ItemLink>
                  )
                </>
              ) : (
                "(no member priced)"
              )}
            </span>
          </>
        ) : (
          <ItemLink className="linklike" item={line.item}>
            {line.displayName}
          </ItemLink>
        )}
      </td>
      <td className="num">{line.unitPrice == null ? <span className="section-sub">no price</span> : formatMoney(line.unitPrice)}</td>
      <td className="num">{line.subtotal == null ? "—" : `${sign}${formatMoney(line.subtotal)}`}</td>
    </tr>
  )
}

export default function RecipeRoiBlock({ roi }: { roi: RecipeRoi }) {
  return (
    <div className="recipe-roi" data-testid="recipe-roi">
      <h4 className="section-title-sm">
        Return {ROI_BASIS} <VerdictTag roi={roi} />
      </h4>
      {roi.verdict === "skill" ? (
        <p className="empty-note" data-testid="roi-skill">
          A skill book or scroll is worth the skill it unlocks, not a trade price, so it gets no market verdict and is
          left out of the money-losing list.
        </p>
      ) : roi.verdict === "unknown" ? (
        <p className="empty-note" data-testid="roi-unknown">
          Unknown: no past trades price {roi.unpriced.length === 1 ? "this line" : "these lines"}, so there is no
          number. Missing: {roi.unpriced.join(", ")}.
        </p>
      ) : (
        <p className="roi-summary" data-testid="roi-summary">
          Sells for {formatMoney(roi.outputValue ?? 0)}, inputs cost {formatMoney(roi.inputCost ?? 0)}, net{" "}
          <strong>
            <RoiNet roi={roi} />
          </strong>{" "}
          credits per craft. The range in brackets runs from the worst case to the best case of each item's usual
          trade spread{roi.verdict === "neutral" ? ", and it includes zero, so this recipe is neutral" : ""}.
        </p>
      )}
      <table tabIndex={0} className="ledger-table" data-testid="roi-lines">
        <thead>
          <tr>
            <th>Line</th>
            <th>Item</th>
            <th className="num">Each</th>
            <th className="num">Total</th>
          </tr>
        </thead>
        <tbody>
          {roi.lines.map((ln, i) => (
            <LineRow key={`${ln.role}-${ln.item}-${i}`} line={ln} />
          ))}
        </tbody>
      </table>
      <p className="section-sub" data-testid="roi-labor">
        Labor is not priced: {formatCount(roi.laborCalories)} calories, craft time{" "}
        {roi.craftMinutes ? formatDuration(roi.craftMinutes * 60) : "none"}.
        {roi.netOfLabor != null && <> Net of labor at your prices: {signedMoney(roi.netOfLabor, formatMoney)}.</>}{" "}
        Base quantities, before upgrade modules and talents. Prices move, so this is not a guarantee.{" "}
        <Link className="linklike" to="/recipes/net-negative">
          Every net-negative recipe
        </Link>
      </p>
    </div>
  )
}

// Every recipe that makes one item, side by side, best return first.
export function RoiCompare({ rows }: { rows: RecipeRoi[] }) {
  const sorted = [...rows].sort((a, b) => (b.net ?? -Infinity) - (a.net ?? -Infinity))
  return (
    <table tabIndex={0} className="ledger-table" data-testid="roi-compare">
      <caption className="section-sub">Each way to make it, {ROI_BASIS}</caption>
      <thead>
        <tr>
          <th>Recipe</th>
          <th>Source</th>
          <th className="num">Net per craft (range)</th>
          <th>Verdict</th>
        </tr>
      </thead>
      <tbody>
        {sorted.map((r) => (
          <tr key={r.recipe} data-testid="roi-compare-row">
            <td>
              <a className="linklike" href={`#${recipeAnchor(r.recipe)}`}>
                {r.displayName}
              </a>
            </td>
            <td>{r.mod}</td>
            <td className="num">
              <RoiNet roi={r} />
            </td>
            <td>
              <VerdictTag roi={r} />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

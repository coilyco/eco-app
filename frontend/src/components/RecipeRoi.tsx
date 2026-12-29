import Card from "./Card"
import { Link } from "react-router-dom"
import ItemLink from "./ItemLink"
import { formatCount, formatDuration, formatMoney, prettifyEcoName } from "../lib/format"
import { recipeAnchor } from "../lib/itemPage"
import { signedMoney, VERDICTS, type RecipeRoi, type RoiLine } from "../lib/recipeRoiApi"

// A recipe's ROI at typical market prices. Flat, one craft deep:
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

function LaborRow({ line }: { line: RoiLine }) {
  const per1000 = (line.unitPrice ?? 0) * 1000
  return (
    <tr data-testid="roi-line-labor">
      <td>labor</td>
      <td>
        {formatCount(line.quantity)} calories{" "}
        <span className="section-sub">
          (at {formatMoney(per1000)} per 1,000, {line.rateMethod ?? "set rate"})
        </span>
      </td>
      <td className="num">{formatMoney(per1000)} / 1k</td>
      <td className="num">{line.subtotal == null ? "—" : `−${formatMoney(line.subtotal)}`}</td>
    </tr>
  )
}

function LineRow({ line }: { line: RoiLine }) {
  if (line.role === "labor") return <LaborRow line={line} />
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
        <Card as="p" className="k-empty empty-note" data-testid="roi-skill">
          A skill book or scroll is worth the skill it unlocks, not a trade price, so it gets no market verdict and is
          left out of the money-losing list.
        </Card>
      ) : roi.verdict === "research" ? (
        <Card as="p" className="k-empty empty-note" data-testid="roi-research">
          A research paper is consumed at a Research Table to make upgrade modules and skill books, so shops rarely stock
          it and it gets no market verdict.
          {roi.outputValue !== null && roi.inputCost !== null
            ? ` At past-cycle prices it would sell for ${formatMoney(roi.outputValue)} against ${formatMoney(roi.inputCost)} of inputs.`
            : " No past trades price every line, so there is no number."}
        </Card>
      ) : roi.verdict === "unknown" ? (
        <Card as="p" className="k-empty empty-note" data-testid="roi-unknown">
          Unknown: no past trades price {roi.unpriced.length === 1 ? "this line" : "these lines"}, so there is no
          number. Missing: {roi.unpriced.join(", ")}.
        </Card>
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
        Inputs include {formatCount(roi.laborCalories)} labor calories at the calorie rate above. Craft time (
        {roi.craftMinutes ? formatDuration(roi.craftMinutes * 60) : "none"}) is not priced.
        {roi.netOfLabor != null && <> Net of craft time at your price: {signedMoney(roi.netOfLabor, formatMoney)}.</>}{" "}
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
    <div data-testid="roi-compare">
      <Card as="p" className="section-sub roi-compare-basis">
        Each way to make it, net credits per craft and its range, {ROI_BASIS}
      </Card>
      <ul className="roi-options">
        {sorted.map((r) => (
          <Card as="li" key={r.recipe} className="roi-option" data-testid="roi-compare-row">
            <a className="linklike" href={`#${recipeAnchor(r.recipe)}`}>
              {r.displayName}
            </a>
            <span className="section-sub">{r.mod}</span>
            <span className="roi-option-net">
              <RoiNet roi={r} />
            </span>
            <VerdictTag roi={r} />
          </Card>
        ))}
      </ul>
    </div>
  )
}

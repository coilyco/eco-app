import Card from "./Card"
import type { ReactNode } from "react"
import EcoRichText from "./EcoRichText"
import ItemPrice from "./ItemPrice"
import { skillLabel } from "./RecipeCard"
import type { ItemPivot, ItemShelfOffer } from "../lib/itemsApi"
import { formatCount, formatMoney, prettifyEcoName } from "../lib/format"
import { hasNoPastSales, isTypicalCycle, POOLED_CURRENCY, type PriceNorm } from "../lib/priceNorm"
import type { PriceSuggestion } from "../lib/priceSuggestion"
import type { Recipe, RecipeIndex } from "../lib/recipesApi"
import type { VolumeClass } from "../lib/priceList"

// The short answers under an item's name: what it sells for, where to buy it, who buys it, how to make it. Each jumps to the section that says why. docs/frontend/item-pages.md.

interface Props {
  /** Null until the market loads, and for good when it fails. */
  pivot: ItemPivot | null
  failed: boolean
  /** False while a miss may only be wrong capitals in the URL, so claim nothing absent. */
  settled: boolean
  suggestion: PriceSuggestion | null
  reference: PriceNorm | null
  hasPriceSection: boolean
  hasShelfSections: boolean
  makes: Recipe[]
  recipes: RecipeIndex | null | undefined
  recipesFailed: boolean
  /** A low-volume item shows its last sale, never an average or an ask. */
  volume: VolumeClass
}

// A shelf that is stocked now beats a price remembered from a past sale.
const bestOffer = (offers: ItemShelfOffer[]) => offers.find((o) => o.source === "live") ?? offers[0]

function Answer({ label, to, testId, children }: { label: string; to?: string; testId: string; children: ReactNode }) {
  return (
    <li data-testid={testId}>
      {to ? (
        <a className="linklike item-answers-label" href={`#${to}`}>
          {label}
        </a>
      ) : (
        <span className="item-answers-label">{label}</span>
      )}
      <div>{children}</div>
    </li>
  )
}

function Offer({ offer, norm, who, count }: { offer: ItemShelfOffer; norm?: PriceNorm | null; who: string; count: string }) {
  return (
    <div className="item-answers-offer">
      <ItemPrice price={offer.price} norm={offer.norm ?? norm} currency={offer.currency} showCurrency />
      <span className="item-answers-where">
        <EcoRichText text={who} />
        {count}
        {offer.source === "live" ? "" : " (from past sales)"}
      </span>
    </div>
  )
}

export default function ItemAnswers({
  pivot,
  failed,
  settled,
  suggestion,
  reference,
  hasPriceSection,
  hasShelfSections,
  makes,
  recipes,
  recipesFailed,
  volume,
}: Props) {
  const sell = pivot ? bestOffer(pivot.summary.supply.offers) : undefined
  const buy = pivot ? bestOffer(pivot.summary.demand.offers) : undefined
  const none = (text: string) => <span className="section-sub">{settled ? text : "Loading…"}</span>

  const noHistory = pivot ? hasNoPastSales(pivot.norm) : false
  let price: ReactNode = none(noHistory ? "No price yet, and no past cycle sold it." : "No price yet.")
  const lastSale = pivot?.trades.find((t) => t.unitPrice !== null)?.unitPrice
  if (volume === "low" && pivot) {
    price =
      lastSale != null ? (
        <>
          <span className="item-price__value">{formatMoney(lastSale)}</span>
          <span className="item-answers-where">last sale, {formatCount(pivot.tradeCount)} this cycle</span>
        </>
      ) : (
        none("No sale this cycle yet.")
      )
  } else if (suggestion && pivot) {
    price = (
      <>
        <ItemPrice price={suggestion.ask} norm={pivot.norm} currency={POOLED_CURRENCY} prefix="ask " suffix=" per unit" />
        {suggestion.sales < 5 && (
          <span className="item-answers-where">
            only {formatCount(suggestion.sales)} sale{suggestion.sales === 1 ? "" : "s"} this cycle
          </span>
        )}
      </>
    )
  } else if (reference) {
    const typical = isTypicalCycle(reference)
    price = (
      <>
        <span className="item-price__value">
          {formatMoney(reference.referencePrice as number)} {typical ? "credits" : (reference.referenceCurrency ?? "credits")} per unit
        </span>
        <span className="item-answers-where">{typical ? "typical past price" : "usual price"}, not from this cycle</span>
      </>
    )
  }

  const [main] = makes
  const others = makes.length - 1

  return (
    <Card as="ul" className="item-answers" aria-label="Quick answers" data-testid="item-answers">
      {!failed && !pivot && (
        <Answer label="Price" testId="item-answer-price">
          <span className="section-sub">Loading…</span>
        </Answer>
      )}
      {pivot && (
        <>
          <Answer label="Price" to={volume === "low" ? "sale-prices" : hasPriceSection ? "price-suggestion" : undefined} testId="item-answer-price">
            {price}
          </Answer>
          <Answer label="Buy" to={hasShelfSections ? "where-to-buy" : undefined} testId="item-answer-buy">
            {sell ? (
              <Offer
                offer={sell}
                norm={pivot.norm}
                who={sell.store}
                count={sell.quantity !== null ? `, ${formatCount(sell.quantity)} in stock` : ""}
              />
            ) : (
              none("Nobody is selling it right now.")
            )}
          </Answer>
          <Answer label="Sell" to={hasShelfSections ? "who-is-buying" : undefined} testId="item-answer-sell">
            {buy ? (
              <Offer
                offer={buy}
                norm={pivot.norm}
                who={buy.owner || buy.store}
                count={buy.quantity !== null ? `, wants ${formatCount(buy.quantity)}` : ""}
              />
            ) : (
              none("Nobody is asking to buy it right now.")
            )}
          </Answer>
        </>
      )}
      <Answer label="Make" to="how-to-make" testId="item-answer-make">
        {recipes && main ? (
          <>
            {main.station ? `At ${prettifyEcoName(main.station)}` : "By hand"}
            {main.skill ? `, ${skillLabel(main.skill.name, recipes)}${main.skill.level > 0 ? ` level ${main.skill.level}` : ""}` : ""}
            {others > 0 && <span className="item-answers-where">{formatCount(others)} more way{others === 1 ? "" : "s"}</span>}
          </>
        ) : recipes ? (
          none("No recipe makes it as its main product.")
        ) : (
          <span className="section-sub">{recipesFailed ? "Recipes can't load right now." : "Loading…"}</span>
        )}
      </Answer>
    </Card>
  )
}

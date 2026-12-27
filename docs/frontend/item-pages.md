# One page per item

Each item has one page, `/item?id=<id>`, holding its market, every recipe that makes it, and what it goes into (teable:coilyco/eco-app#8383).

Under `Market` it suggests an ask and a bid from its own sales.

## The short answers

Under the name, four rows answer what most readers came for (COI-4723, `components/ItemAnswers.tsx`): the price to ask, the cheapest shelf selling it, the best-paying buyer, and where it is made. Each row jumps to its section. A stocked shelf wins over a price remembered from a past sale. They claim nothing while the market is loading or has failed, and on a phone the title is the item's name alone so all four fit the first screen.

The price row and the Suggested price block show with no `show=` flag. That flag only picks which fact a pasted link's preview leads with. When no past cycle sold the item, the price row and the Suggested price block say so (COI-5344).

## The base-price list

`/items` lists each item's usual price, what it went for in a typical past cycle, and sorts by it (COI-5344). `/preview/items.json` carries a `norm` on every row, the same one the item and tag pages read. An item no past cycle sold shows "none yet".

The list also holds every item a past cycle priced that this cycle has not touched yet, as a row with `pastOnly` and no trades (COI-5360), so a new cycle prices from it before anything sells. `norms.add_past_items` adds them, linking each by the baseline's id, then the recipe graph's, then the id spelled from its name. About 120 names no spelling reaches, mostly paint buckets, are left out.

## Sections open on a click

Every section after the short answers is a `components/Disclosure.tsx`: a title and one figure stay on screen, the body opens on a click (COI-5841). A link into a section opens it (`#how-to-make`, `#recipe-<name>`, the short answers' jumps), and a reader's own click wins over the default from then on. Numbers carry their meaning in their labels, so a section holds rows like "Sales this cycle 20, 0.14 to 0.4 each" and a line of prose only where a figure cannot say it.

## Which end leads

How many sales an item usually has in one cycle picks the layout. The server reads it as `typicalCycleSales` on `/preview/item.json`, the median over the earlier cycles that sold it (`item_prices.typical_cycle_sales`). `lib/priceList.ts` owns the cut points, measured from the 1,666 items in the norms file on 2026-12-27:

* **Low, under 20.** 1,437 items, Skid Steer is 2. The plain price list leads and is open, and no aggregate shows: no suggested price, no typical price, no range. The Price answer reads the last sale. An item no earlier cycle sold reads as low.
* **Middle, 20 to 49.** 147 items. Aggregates and the list are both open.
* **High, 50 or more.** 82 items, Dirt is 59, Corn 65, Iron Bar 201. The suggested price and the histogram lead, and the list and timeline start closed.

No item has thousands of sales in one cycle, the busiest item-cycle is about 500. Thousands are only totals across cycles, so every item's full list exists and is never dropped, only collapsed.

## Every sale price

Under "Every sale price" (COI-5841, `components/ItemPriceList.tsx`) a reader gets every price the item has sold at, as bare numbers, newest first, 100 to a page, and under "Price spread" a histogram of the same numbers. Nothing is sampled, deduped or capped, and no player, store or currency name rides along.

* **Lazy.** `/preview/item-prices.json?item=<pivot id>` loads only once one of the two sections is open, never with the page, so a first visit stays under the weight cap.
* **Groups.** The reply holds one group per source and cycle, newest first (`item_prices.py`). The `live` group is the current cycle's trade ledger. Hourly rollup rows carry no item or price, so `rollupTrades` counts what they leave out. With more than one group the sections offer a cycle filter that narrows list and chart together, each option carrying its count.
* **History.** Each `history` group is one cycle from `data/eco_trades_prices.json.gz`, every #eco-trades sale as an item, a price, a cycle and a time, with no name of any kind, the live cycle's too. `just trades-baseline prices RAW.jsonl... --latest-cycle N` builds it from the same dump and cycle boundaries as the norms. The ledger keeps few priced rows per item, because older ones fold into hourly rollups with no price, so the file is the fuller record. A ledger row is listed in the `live` group only when no file row pairs with it (same price, closest in time within two hours, one to one), so a sale in both shows once and a sale newer than the file still shows. With no world clock the pairing goes by price alone.
* **Trade log.** With `ECO_TRADE_LOG` set, the server's own priced log is the live cycle from its first sale on, and the history file covers the part before it ([trade-log](../trade-log.md)).
* **Plain numbers.** The list skips `ItemPrice` and its norm note on purpose, because Kai asked for plain numbers.

## The id

The key is the item id with its `Item` suffix dropped (`AcornPowderItem` becomes `AcornPowder`). `lib/itemPage.ts` owns the rule (`itemPageId`, `itemPageHref`) and `components/ItemLink.tsx` builds every item link through it.

The rule also folds the recipe export's split spellings onto one page. Byproducts arrive as `GoldScrap` and ingredients as `GoldScrapItem`, so `/item?id=GoldScrap` covers both. Six items split this way (gold, copper, iron and wood scrap, tailings, wet tailings).

The market pivot is keyed by the game's class name. The page takes it from the item's own recipes when there are any, which finds skill books (no suffix), and otherwise uses the suffixed spelling (`pivotItemFor`).

## Loading

The whole recipe graph is 1.2 MB and sent uncompressed, too heavy for the page every price links to. The page loads only the item's own recipes up front, through the service's `?product=` filter (about 2 KB). "What it's used in" and "Also comes out of" need the whole graph, so they load when the reader taps "Show what uses ...".

## Recipes as cards

A recipe is a card (`components/RecipeCard.tsx`) on its primary product's page, anchored `#recipe-<name>`. The main recipe comes first: the one named like the page, then any the export marks as its family's default. A recipe with byproducts lives under its first product, and each byproduct's page lists it under "Also comes out of", linking to that card.

## Old links

* `/item?item=<full id>` redirects to `/item?id=<id>` and keeps its filters.
* `/recipe?id=<name>` loads the graph and redirects to `/item?id=<product>#recipe-<name>`, scrolling to and focusing the card. An unknown name shows a not-found note, never a 404.

`/recipe` stays in `data/spa_routes.json` so the server keeps serving the shell for it. Both routes are `noindex`, so the redirects run in the client.

Stations display without their class suffix (`MillObject` reads "Mill") through `prettifyEcoName` in `lib/format.ts`. The frontend no longer reads the service's `stationDisplayName`.

`src/test/itemPageGraph.test.ts` runs the resolver over the whole shipped graph (`data/eco_autogen_data.json.gz`): every recipe lands on a page showing its card, every byproduct's page links back, every item id maps to a covering page.

# One page per item

Each item has one page, `/item?id=<id>`, holding its market, every recipe that makes it, and what it goes into (teable:coilyco/eco-app#8383).

Under `Market` it suggests an ask and a bid from its own sales.

## The short answers

Under the name, four rows answer what most readers came for (COI-4723, `components/ItemAnswers.tsx`): the price to ask, the cheapest shelf selling it, the best-paying buyer, and where it is made. Each row jumps to its section. A stocked shelf wins over a price remembered from a past sale. They claim nothing while the market is loading or has failed, and on a phone the title is the item's name alone so all four fit the first screen.

The price row and the Suggested price block show with no `show=` flag. That flag only picks which fact a pasted link's preview leads with. When no past cycle sold the item, the price row and the Suggested price block say so (COI-5344).

## The base-price list

`/items` lists each item's usual price, what it went for in a typical past cycle, and sorts by it (COI-5344). `/preview/items.json` carries a `norm` on every row, the same one the item and tag pages read. An item no past cycle sold shows "none yet".

The list also holds every item a past cycle priced that this cycle has not touched yet, as a row with `pastOnly` and no trades (COI-5360), so a new cycle prices from it before anything sells. `norms.add_past_items` adds them, linking each by the baseline's id, then the recipe graph's, then the id spelled from its name. About 120 names no spelling reaches, mostly paint buckets, are left out.

## Every sale price

Under "Every sale price" (COI-5743, `components/ItemPriceList.tsx`) a reader loads every price the item has sold at, as bare numbers, newest first, 100 to a page, with a histogram of the same numbers. Nothing is sampled, deduped or capped, and no player, store or currency name rides along.

* **Lazy.** `/preview/item-prices.json?item=<pivot id>` loads on the button, never with the page, so a first visit stays under the weight cap. A trade-heavy item runs to thousands of prices.
* **Groups.** The reply holds one group per source and cycle, newest first (`item_prices.py`). The `live` group is the current cycle's trade ledger. Hourly rollup rows carry no item or price, so `rollupTrades` counts what they leave out. With more than one group the page offers a cycle filter that narrows list and chart together.
* **History.** Each `history` group is one earlier cycle from `data/eco_trades_prices.json.gz`, every #eco-trades sale as an item, a price, a cycle and a time, with no name of any kind. `just trades-baseline prices RAW.jsonl... --latest-cycle N` builds it from the same dump and cycle boundaries as the norms. The live cycle's share of it stops where the ledger's detailed rows begin, found from the world clock, so a sale in both is listed once. With no world clock that share is left out.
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

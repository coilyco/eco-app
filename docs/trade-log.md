# Trade log (priced sales the ledger folds away)

The Eco server's exporter keeps one priced row per trade only for a few of them. Most of a cycle's trades (6,518 of 6,817 on 2026-12-27) arrive as hourly rollups with no item or price, so the item page's every-sale list cannot come from the ledger alone (COI-5841, [item-pages](frontend/item-pages.md)). Until now the missing prices came from the #eco-trades Discord channel, where the DiscordLink mod posts every trade as an embed. This log replaces that for new sales.

## The file

One JSON object per line, appended as each sale completes, in one file per world (a new world, so a new cycle, starts a new file):

```json
{"v":1,"t":1798349797,"item":"IronBarItem","p":0.6,"q":80}
```

* `v` - format version, `1`.
* `t` - epoch seconds, UTC, when the sale happened.
* `item` - the Eco item type id as the exporter writes it (`ItemUsed`), such as `IronBarItem`.
* `p` - unit price, currency amount divided by quantity, rounded to 4 decimals. A bare number: no currency id or name, because personal currencies are named after players.
* `q` - units in the sale.

No player, store, owner or currency field belongs in the file. A line a reader cannot parse is skipped, so the writer may be killed mid-line.

## The reader

`item_prices.py` reads the path in `ECO_TRADE_LOG` (read-only, like `ECO_MODDED_RECIPE_EXPORT`). Unset or unreadable, nothing changes. Set, its rows are the live cycle's sales from its first sale on, and `data/eco_trades_prices.json.gz` fills the live cycle before that. Ledger rows still pair against the result, so a sale shows once.

# Price history

Norms, `price_by_stage`, upgrade shorthand. Code: `norms.py`, `upgrade_words.py`.

## Norms by cycle and stage

`data/eco_trades_norms.json.gz` is "what this usually goes for" per cycle and upgrade stage (teable:coilyco-gaming/eco-app#6215). `just trades-baseline fetch|norms` builds it from the #eco-trades dump (player names, never committed).

- **Cycles are inferred.** A 14+ day idle run is a boundary, as is a 3+ day run at currency turnover 0.5 or more. The newest is `--latest-cycle`, so one wrong boundary shifts every older number.
- **Upgrade stage** is the tier of the highest upgrade module traded so far in the cycle: none, Basic, Advanced or Modern (COI-6393). Eco 14 has one module per tier (`Basic Upgrade`) and tiered specialist modules, where older cycles had `Basic Upgrade 1` to `4` and Scholars forms. All of them fold into their tier, and a specialist takes its tier from `upgrade_words.SPECIALISTS`, not from a word in its name. It lags the true tech level.
- **Cross-cycle** `crossCycle.<stage>` is each cycle's stage median over its `basketIndex`, medianed across cycles. 1.0 is a typical cycle. Tests: `tests/test_trades_norms.py`.
- **Day 0** (COI-4517). A live cycle not in the file has no `basketIndex`, so 1.0 stands in. `normContext.referenceBasis` is then `typical-cycle` with `indexRange` (the past cycles' low and high index), `price_by_stage` sets `basis` and `basisNote`, and the item page shows a typical past price with that range. No `multiple`, since no live currency matches.
- **Rebuild** by hand: `fetch`, then `norms --latest-cycle N`. A cycle indexes once its trades show a primary currency and basket items.

## Recency and the live cycle

`referencePrice` weights recent trades above old ones (COI-5330). Tests: `tests/mcp/test_norms_recency.py`.

- **Past cycles** weigh in by a weighted median, halving every 3 cycles back from the newest in the file.
- **The live cycle's ledger** prices too. Its basketIndex comes from 10+ basket items with 5+ live trades each, against the same item levels the builder uses. Until then the day-0 rule holds.
- **Each live trade** halves in weight every 7 days, because most stages unlock in a cycle's first three weeks.
- **Blend.** History counts as `MIN_N` trades of weight, so live trades lead once theirs passes it. The norm's `live` field gives `n`, `weight`, `share`, `median`. `normContext.live` gives the index.
- **Prices quote in the live currency** once it indexes, so `multiple` works on live prices. Rollup rows and items with no past trades price nothing.

## The norm on every listed price

Kai's decision, teable:coilyco/eco-app#8368. `norms.py` owns the lookup and the dispatcher attaches it to every route in `PRICE_FIELDS`. A new tool joins that map or `NO_PRICE_TOOLS`, or `tests/mcp/test_norms.py` fails.

- **Live stage** is the highest upgrade in the current cycle's ledger, the cycle from `/info`. Both cache 10 minutes.
- **Per object** `norm`: `basis` (`stage`, `all`, null), `n`, `fallback`, `referencePrice`, `multiple` (live primary currency only), `median`, `p25`, `p75`. Per payload: `normContext`.
- Ledger prices carry currency ids, so they get no `multiple` until the name map is live (eco-app#217).

## Median price per stage

`price_by_stage(item, stage?)` returns one median per upgrade stage (teable:coilyco/eco-app#8423). It is in `NO_PRICE_TOOLS` because its stages already are the norm.

- **Resolution** is exact, never fuzzy. A miss returns `resolved: null`, with `candidates` only when 2 to 5 names hold the word.
- **A tag** answers too (COI-4522). Words that name a tag, such as `Wood`, "wood log" or "wood log pricing", return `kind: "tag"`, `tag`, `tagName`, `median` and `range` of the members' usual prices, and `members` (item, `itemId`, `price`, `n`), cheapest first, unpriced last, capped at 100 with `memberCount` as the whole. `resolved` stays null, since it names an item. A trailing "tag" picks the tag over a same-named item, and without it the item answers with `alsoTag`. Code: `tag_words.py`.
- **Asking words** ("how much is a ... worth") come off the two ends once the words as given fail to match.
- **Floor** is `firstTradedStage`. No row sits below it.
- **Estimates** fill the floor to Modern. Stages under `MIN_N` get `estimated: true`. Between real stages, linear on the stage index. Past the outermost, flat carry.
- **`reply`** is one line within the 280-character cap, `~` marking estimates. `item` fills from `eco://vocab/priced-items`.

## Upgrade shorthand

Members write `au3`, `SBU4`, `bu5` or `MU0` (teable:coilyco/eco-app#8425). `upgrade_words.py` reads `(s)?([bam])u ?([0-5])`, case-insensitive. `s` is Scholars.

- **As the item.** `xu1`-`xu4` is `<Tier> Upgrade n`. `xu0` and `sxu5` name no item.
- **Specialist modules are the 5 of their tier**, by the tier-4 module the Eco 0.14 recipe consumes. `upgrade_words.SPECIALISTS` holds the table. A bare `xu5` lists them.
- **As a stage qualifier**, through `stage` or a token in the phrase (`iron at au3`). `xu0` is the stage before the tier, and `xu1` to `xu5` are the tier. A pre-14 name like `Advanced 2` folds into `Advanced`. The phrase is tried as an item first.
- **The reply leads with the asked stage** and says it is the market median, not the crafting cost. `eco://vocab/stages` maps tokens to stages.

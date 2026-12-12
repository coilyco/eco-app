# The daily page

`/daily` is today's trade and craft, `/daily?day=N` an earlier server day of the cycle (COI-4536). Page `frontend/src/pages/Daily.tsx`, data `/preview/daily.json`, code `src/eco_mcp_app/daily.py`.

## What a day is

Server day N is seconds `(N-1) * 86400` to `N * 86400` of the cycle, cut by the stamp on each exporter row. It is not a calendar date. A date would need the cycle's wall-clock start, which the server does not report, and it would drift whenever the server is offline.

## What it shows

* **Totals** - trades, units, items, players, shops, items crafted, and money per currency. Currencies are never added together.
* **Most traded** and **prices against typical** - the median price in the day's busiest currency over the typical price of [price history](price-history.md), for items traded twice or more. While the cycle has no indexed trades, the typical price is in a past cycle's money and the page says the gap is rough.
* **First time this cycle** - new shops, new sellers, and items crafted for the first time, which stands in for unlocked recipes.
* **Wanted, nobody selling** - open buy orders with no seller, the list `/jobs` ranks crafts from. It is a shelf as it stands now, so only today has it.

## Old days

A day is computed on request, with 60 seconds of caching and no scheduled job. The game server later merges old rows into hourly totals that name no item, shop or buyer. Then the page serves `data/daily/cycle-C-day-N.json` if one was committed, and otherwise shows the totals and says the rest is gone.

`just daily-snapshot N` writes that file from the live page once day N has closed, with no player names, and refuses a day that is partial or unread. Nothing runs it on a schedule.

## Link preview

`link_preview_daily.py` puts the day's trade count, most-traded items, biggest price gap, most-crafted and wanted items in the preview. The card address always carries `day`, so a link posted today keeps its day. An unread day keeps the route's static words.

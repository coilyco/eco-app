# The daily page

`/daily` is today's trade and craft, `/daily?day=N` an earlier server day of the cycle (COI-4536). Page `frontend/src/pages/Daily.tsx`, data `/preview/daily.json`, code `src/eco_mcp_app/daily.py` and `daily_keep.py`.

## What a day is

Server day N is seconds `(N-1) * 86400` to `N * 86400` of the cycle, cut by the stamp on each exporter row. It is not a calendar date. A date would need the cycle's wall-clock start, which the server does not report, and it would drift whenever the server is offline.

## What it shows

* **Totals** - trades, units, items, players, shops, items crafted, and money per currency. Currencies are never added together.
* **Most traded** and **prices against typical** - the median price in the day's busiest currency over the typical price of [price history](price-history.md), for items traded twice or more. While the cycle has no indexed trades, the typical price is in a past cycle's money and the page says the gap is rough.
* **First time this cycle** - new shops, new sellers, and items crafted for the first time, which stands in for unlocked recipes.
* **Wanted, nobody selling** - open buy orders with no seller, the list `/jobs` ranks crafts from. It is a shelf as it stands now, so only today has it.

## Old days

A day is computed on request, with 60 seconds of caching. The game server later merges old rows into hourly totals that name no item, shop or buyer. Craft rows merge within hours, so a day loses detail before it closes.

## Saving

With `ECO_DAILY_DIR` set, the web app reads the server every ten minutes and adds each unmerged row to `working/cycle-C-day-N.json.gz` there (COI-4544). When the server's day count closes a day, it writes `cycle-C-day-N.json`, and a closed day is served from that file. The deploy points `ECO_DAILY_DIR` at a volume. Unset, nothing is saved.

A day whose trades merged before any read saw them is not saved. Crafts that merged before the first read stay counted without an item. The log says `daily keep:` for each read and each saved day.

A day still in `working/` when its cycle ends is saved too: once the server names a later cycle, or once it has gone unanswering for a whole server day with nothing new held, as after a meteor. A saved day is never rewritten this way.

## Reading held rows

The first-time lists need every earlier day, and the server has merged those. A day is read from `working/` when the held rows and the server's unmerged ones together are every event it counts. That also keeps today's page whole after the server merges part of it. A day short of even one row is left as the server has it, so the lists it would feed say they can't be told.

## Saving by hand

`just daily-snapshot N` writes a closed day from the live page to `data/daily/`, with no player names, to commit. It refuses a day that is partial, unread or already served saved. The page reads the volume first, then `data/daily/`.

## Link preview

`link_preview_daily.py` puts the day's trade count, most-traded items, biggest price gap, most-crafted and wanted items in the preview. The card address always carries `day`, so a link posted today keeps its day. An unread day keeps the route's static words.

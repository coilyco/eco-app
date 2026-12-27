# Link previews that carry the facts

Paste a link into Discord and the preview says what the page would say: a price, what is on sale, who is online. The service writes it into the served `<head>`, since preview scrapers run no script (COI-4524).

## Aiming a link at one fact

Add `show=` to the URL. Pages carry a "Copy link to this" control that does it and says so. Fragments never reach the server, so `#price` cannot work.

* `/item?id=<id>` - `show=price` (the default), `sale`, `buy`, `make`, `used`, `made`. Also on `/uses/price?item=`.
* `/tag?id=<tag>` - `show=price` (the default) or `sale`.

The fact named leads `og:title` and is the large figure on the image. The others follow. An unknown value changes nothing and is dropped from `og:url`.

## What each route says

* **One thing** - `/item`, `/tag`, `/recipe`, `/species`, the `/uses` tools with `item=` or `store=`, and `/find?q=` when the words name a tag or item: that thing's facts.
* **Overviews** - home, mods, jobs, trade, crafting, items, recipes, civics, the `/uses` pages, map and species: a live summary.
* **Static** - the cycle 14 pages and the replay page: `previewTitle` and `previewDescription` in `data/spa_routes.json`, for words longer than a search result takes.
* **Gated** - `/replay` says only that it needs a password. Nothing behind it is ever read for a preview.
* **No player page exists.** `/users` redirects home.

`tests/mcp/test_link_preview.py` fails when a manifest route has no answer.

## Rules

* **The page's numbers, the page's labels.** Builders read the same `/preview*` and `/jobs/api` payloads the pages fetch, in process. A price says "typical past", "usual", "this cycle" or that it is live, as [price-norms](price-norms.md) does. Math the page does in the browser is repeated in `link_preview_things.py` and held equal by shared cases.
* **No claim from an unread payload.** A server that cannot be read still answers 200 with empty lists and a warning naming the error. Such a payload counts as unread, so the preview keeps the route's own words instead of saying "none".
* **Nothing typed is echoed.** `og:url` and the image address carry only values a builder recognized. An unknown item gets the route's static card.
* **Only `og:*` changes.** The tab title and `meta description` stay the manifest's short words.
* **Densest first.** `og:title` holds 256 characters and `og:description` 350, the limits Discord shows. Whole facts are kept or skipped, never cut.

## Image

`/og/fact.png?page=<route>&...&v=<digest>` draws the same facts at 1200x630 with Pillow, in the same rounded frame and 600 title as the build-time cards ([og-cards](og-cards.md)). The background and fonts come from `frontend/scripts/og-cards.mjs` at build. `v` changes when the facts do, so Discord fetches the new picture. The footer says when the facts were read, since Discord keeps a preview long after.

## Caching and speed

Facts are reused for 2 minutes and served stale for up to 30 while a fresh read runs. A preview bot waits up to 8 seconds, a person 0.3, so no page load waits on it.

Code: `src/eco_mcp_app/link_preview*.py`. Words for routes without facts: [page-meta](page-meta.md). Build-time cards: [og-cards](og-cards.md).

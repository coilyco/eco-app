# eco-app features

Inventory of what ships from this monorepo. Component detail lives in the docs linked below.

- **Fused service** - one image, one uvicorn process, `eco_mcp_app.http_app:app`, port 4000.
- **MCP server** - `src/eco_mcp_app/`, stdio and Streamable-HTTP at `/mcp/`. Nineteen read-only operations register once through `DualRouteRegistry`. Pages and tools that usage showed nobody opening are cut, with each retired URL a 301 in `data/spa_routes.json` (COI-5417). The cycle 14 3D scenes under `/cycle-14` are back, linked from the homepage (COI-5771).
- **Reply templates** - one-line answers on a tool's `_meta` under `coilyco/templates`, plus vocabulary resources, so a router answers without an LLM.
- **Historical price norms** - every listed item price carries its past-cycle norm at the live upgrade stage, from `data/eco_trades_norms.json.gz` blended with the live cycle's recency-weighted trades ([price-history.md](price-history.md), [frontend/price-norms.md](frontend/price-norms.md)).
- **Mod inventory and world-generator metadata** - `get_mods` and `worldGenerator` on `get_world`, null with a warning when unmounted. They replace the retired `/admin` MCP (COI-763).
- **React frontend** - `frontend/`, a Vite SPA served at `/`, coilyco kit under an Eco green theme ([item-pages](frontend/item-pages.md)). Each item page answers price, buy, sell and make under the item's name. Its sections open on a click, and every sale price the item has sold at (live ledger plus a name-free past-cycle file) is listed 100 to a page with a histogram, leading with the list for rarely sold items and the aggregates for busy ones.
- **Installable app** - Android Chrome installs the SPA with an offline shell, and price data is never cached ([pwa](frontend/pwa.md)).
- **Price search** - one box on every page reaches any item or tag, by name, id, shorthand or a question, `price_by_stage` answers a tag with its members and their usual prices so the box and the MCP tool agree, each tag has a page leading with one price for the tag (median, range, cheapest on sale) over its members, items link their tags, and URL ids take any capitals ([item-search](frontend/item-search.md), [tag-prices](frontend/tag-prices.md)).
- **Balance page** - `/balance` lists every server setting and recipe that differs from the base game, base game beside ours, with the eco-ops commit each half reflects, both read from generated files, recipes shared by a tag folded into expandable group rows, also as JSON ([balance](balance.md)).
- **Recipe ROI** - each recipe card shows its net per craft at typical market prices with a per-line breakdown, an item page compares its recipes side by side, and `/recipes/net-negative` lists every losing recipe by source mod, also as JSON ([recipe-roi](recipe-roi.md)).
- **Town layer** - `/map?layer=towns` draws homesteads, town foundations and where a town can be founded, from the server's live deeds ([town-layer](frontend/town-layer.md)).
- **Daily overview** - `/daily` and `/daily?day=N`, one shareable page per server day of trade and craft, with its own link preview. Closed days save themselves to a volume before the game server merges their detail ([daily](daily.md)).
- **Player-hours infographic** - `just eco-infographic` renders one portrait US Letter sheet, PDF and PNG, of cycle 16 player-hours against the mean and range of three past cycles, in the Sirens infographic house style, every figure computed from a committed series ([eco-infographic](eco-infographic.md)).
- **Kit checks** - vitest holds every route and the price pages to axe, the CSS to token contrast and a 14px type floor, and the built SPA to a first-visit weight budget. CI opens no browser, so look at layout changes in one.
- **Jobs API** at `/jobs/api` and **Replay API** at `/replay/api`, behind the page password or a Discord staff sign-in, with a public front door on `/replay` ([replay/README.md](replay/README.md)).
- **Telemetry** - OTLP init in `eco_mcp_app/telemetry.py`, plus Sentry errors, traces and ERROR-level logs (backend and SPA) when `SENTRY_DSN` is set. Server spans carry allowlisted query values as `eco.query.<key>` (list in `DEFAULT_SPAN_QUERY_KEYS`, replaced by `ECO_SPAN_QUERY_KEYS`), a `url.query` with every other value redacted, and `user_agent.synthetic.type` for probes, monitors, seat browsers and crawlers.
- **Web analytics** - the Cloudflare beacon on every page when `CF_WEB_ANALYTICS_TOKEN` is set, a Privacy footer link always ([web-analytics](frontend/web-analytics.md)).
- **Crawl surface** - `robots.txt`, `sitemap.xml`, `301`s, `404`s and index posture from `data/spa_routes.json`.
- **Server status JSON** - `/preview/eco-info.json` carries what DiscordLink's Server Status embed showed, for Echo's #eco-info widget. Session times, admin tags, active citizens and influence need the jobs mod's `/api/v1/status` and read null without it ([eco-info](eco-info.md)).
- **Job board and towns JSON** - the jobs mod's `/api/v1/labor-board` lists open work orders that need labour, with each required skill and level, and `/api/v1/towns` lists founded towns with their citizens' specialties, for the job board page ([contract](../mods/jobs/docs/labor-board-towns.md)). The page is `/labor`: work waiting with a "who are you" check against each order's skills, and per-town gaps with holders who have no town first.
- **Law card** - `/og/law.png?key=` draws a law like the in-game law window from a mounted Law export and the game's own `Description` text, labelled "rendered from the law file" ([law-card](law-card.md)).
- **Law catalog page** - `/laws` lists every eco-ops catalog law as text, searchable in plain words, with the card eco-ops `render_law.py` drew at deploy for each (`/preview/laws.json`, `/laws/<key>.svg` and `.png`, [law-card](law-card.md)).
- **Link previews** - every route's preview carries its facts and a matching image, `show=` aims a link at one of them, and pages carry "Copy link to this" ([link-previews](frontend/link-previews.md)). Static cards are drawn at build time ([og-cards](frontend/og-cards.md)).

**Data surfaces.** [laws](laws.md), [recipes](recipes.md), [modded-recipes](modded-recipes.md), [calculator](calculator.md).

**Mods, build, dev.** In-game C# plugins live in `mods/`, built with the `just build-mod-*` verbs ([mod-packages](mod-packages.md)). The offline dev loop is the snapshot harness in `src/eco_snapshot/`. Deploy lives in `coilyco-bridge/deploy/services/eco-app`. `just join-watch` proves a real client reached the world and stayed.

## See also

- [README.md](../README.md), [AGENTS.md](../AGENTS.md), [justfile](../justfile).

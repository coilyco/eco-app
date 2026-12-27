# eco-replay ("Kaihronicler")

Player-action recorder for an [Eco](https://play.eco/) server, surfaced read-only on the website. The mod is the source of truth, the Python API a thin re-server, the SPA the view.

1. **C# Eco mod** (`mods/replay/src/`) - implements `IGameActionAware`, receives each `GameAction`, appends one JSON object per line to `Storage/EcoReplay.jsonl`. No SQLite or native dependency.
2. **FastAPI JSON API** (`src/eco_replay/`) - reads the mod's `/api/v1/events` endpoint, the JSONL via `ECO_REPLAY_FILE`, or a mock fallback. Mounted by the fused service at `/replay/api`, rendered at `/replay`.

## Run and configure

```sh
just build-mod-replay
just http
just frontend-dev
```

Set `ECO_REPLAY_FILE` or `ECO_REPLAY_UPSTREAM_URL` (separate from the jobs `UPSTREAM_URL`). With neither, the API serves mock events and the SPA shows a banner. A source that rejects, times out, or returns malformed JSON gives a `503` with `error.code: replay_upstream_unavailable`.

## Sign-in

Every route under `/replay/api`, docs and OpenAPI included, needs the page password (COI-4434) or a [Discord staff session](discord-sign-in.md). The server enforces it: `POST /page-auth` with `{"password": ...}` sets an `eco_page_unlock` cookie for 30 days, and a request without a valid one gets `401` with `error.code: page_password_required`. `GET /page-auth` answers `{required, unlocked}`. Changing the password revokes every cookie.

Set the password with `ECO_PAGE_PASSWORD`. With none set, mock data stays open and a real source is refused. `just http` points at a real source, so set the variable to read replay locally.

From a shell, keep the cookie in a jar:

```sh
curl -c jar -H 'Content-Type: application/json' -d "{\"password\": \"$ECO_PAGE_PASSWORD\"}" https://eco.coilyco.ai/page-auth
curl -b jar https://eco.coilyco.ai/replay/api/v1/events/stats
```

## What gets recorded

Every `GameAction` through `ActionUtil.ActionPerformed`. Each row has `id` (monotonic, recovered after restart), `unixTime`, `gameTime`, `type`, `citizen`, and a best-effort bounded JSON `body`. `ItemCraftedAction` is the exception: each `WorkOrder.CompleteIteration` is one row with a fixed scalar `craft-iteration/v1` body (item, station, byproduct, position, `iterations: 1`).

## Storage and retention

`Storage/EcoReplay.jsonl` is append-only. A background writer owns a bounded 4,096-row channel and batches writes, so the game thread never does disk I/O, and a saturated queue sheds new rows. The newest 2,000,000 valid rows are kept, compacted by streaming into a temp sibling and atomically replacing the file. Queries stream and skip malformed rows and a partial final line. The legacy `Storage/EcoReplay.db` is never read or imported. Importing it is a separate operator-approved task.

## Endpoints

* Mod: `GET /api/v1/events` (`citizen`, `type`, `limit` up to 1,000, `since` in Unix seconds, exclusive `beforeId`) and `/api/v1/events/stats` (`{ ready, total }`).
* API: `GET /replay/api/v1/events` (`citizen`, `type`, `limit`), `/events/stats`, and `/meta` (`{ mockData }`).
* MCP: `get_replay` (`citizen`, `type`, `since`, `beforeId`, `limit`) reads the same source through `eco_replay.main.fetch_events`, with the admin key (`ECO_ADMIN_API_KEY` or the SSM admin token), so the caller passes none. It scans the newest 1,000 matching events and returns counts by citizen, type and position, then the newest `limit` rows (default 50) as id, time, type, citizen and position, never a body. `nextBeforeId` pages back. Example: who harvested a claimed plot is `type=<harvest action>` plus `since`, then the `position` rows compared with the claim.

## Validation

`just test`, `just build-mod-replay`, `just test-mod-replay`. Mod project: [`EcoReplay.csproj`](../../mods/replay/src/EcoReplay.csproj). Inventory: [docs/FEATURES.md](../FEATURES.md).

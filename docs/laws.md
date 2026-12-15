# Law text

`GET /preview/law.json?name=<law>&state=<Active|Removed|Draft|Proposed>` returns a
law's plain text, repealed laws included. `src/eco_mcp_app/laws.py` reads Eco's
`/api/v1/laws` feed, which ignores `byStates` and lists every state (read live
2026-12-15), then strips the rich-text tags with `strip_law_markup`. Each match carries `text` (the whole law) and `sections` (`title`, `text`), split on Eco's Header style. It needs no
game-server change and no restart, which is why Sirens Echo uses it to explain a
PreventGuard repeal (COI-5150).

* **Match** - exact name, case-insensitive. `state` is optional.
* **Duplicates** - names are free text and the feed has no settlement, so `matches`
  is newest id first and `matchCount` says how many shared the name.
* **Errors** - `400` for a blank name or unknown state, `502` when the Eco feed fails.

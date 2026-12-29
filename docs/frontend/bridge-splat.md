# The bridge splat page

`/cycle-16/bridge` shows the cycle 16 stone bridge as a Gaussian splat (COI-6309). It is a config for the shared `frontend/src/pages/SplatPage.tsx`, like the cycle 14 pages (see [biodrive-splat.md](biodrive-splat.md)), with three differences.

* **Not indexed, not linked.** The route is `crawl: noindex` in `data/spa_routes.json`, so it is out of `sitemap.xml` and answers with `X-Robots-Tag: noindex, follow`. It sits outside `/cycle-14/`, which keeps it off the index page that lists every route under that prefix. Nothing on the homepage or in the nav points to it, and its own `back` link is `null`.
* **Temporary.** The splat is a test capture. The page and the file come down on 2027-01-27 unless Kai keeps them, and a full-quality capture (COI-6340) replaces the file at the same key.
* **The splat** is `bridge-v1.sog` on the files host under `https://files.coilysiren.me/eco/tmp/2027-01-27/` (7,518,839 bytes, sha256 `3d0e829d...66680`). The prefix expires with the date.

## Take it down

Delete these, in one pull request:

* `frontend/src/pages/BridgeSplat.tsx`, `frontend/src/pages/BridgeSplat.test.tsx` and `frontend/src/assets/bridge-v1-hero.webp`
* the `BridgeSplat` import and line in `frontend/src/routes.tsx`
* the `/cycle-16/bridge` entry in `data/spa_routes.json`, and `frontend/src/assets/og-art/bridge.jpg`
* the `/cycle-16/bridge` line in `STATIC` in `src/eco_mcp_app/link_preview_pages.py`
* this file

If Kai keeps it, change the title and the facts to the full capture's, switch `crawl` to what she chooses, and drop the TEMPORARY note.

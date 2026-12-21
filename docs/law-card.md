# Law card

`GET /og/law.png?key=<name>` draws a law like the in-game law window: a Triggers panel, then an If and a Then
panel per IfThenBlock, nested the way the game nests rows. `src/eco_mcp_app/law_card.py` reads one Law file
written by EcoCivicsImportExportMod (`/civics export`), and draws flat shapes in Exo 2 (an open font picked by eye, not the game's) with no art or
font from the game files. Every image ends in a footer saying **rendered from the law file**, because it is drawn from
the file and is not a capture. A real capture takes precedence wherever one exists.

* **Where the files come from** - the deployment mounts a directory of `<key>.json` files and sets
  `ECO_LAW_CIVICS_DIR`. The files are not in this repository, which is public. Unset, or no such key, is a 404.
* **Key** - lowercase words joined by single dashes, matched before it touches a path. A file that is not a Law
  (an election, a demographic, a constitution) is a 404, and so is one over 1 MB.
* **Shape read** - `properties.Sections[]` with `Title`, `UserDescription`, `Triggers[]` (`Trigger`, `Configs[]`)
  and `IfThenBlocks[]` (`If.List`, `Comparison`, `Then` as one action or a list). A block with no conditions
  after the first is the game's Else. A property it does not know still becomes a row.
* **Eco's own text** - the plain-language lines above the panels are Eco's, never ours. The game writes them
  itself, and `GET /api/v1/laws` returns them as `Description` in its rich-text markup (`<style>`, `<icon>`,
  `<color=#RRGGBBAA>`, `<foldout>`). `law_text.py` parses that markup and the card draws each clause in
  the game's order and colours, one block per section. The deployment puts the verbatim `Description` beside the
  export as `<key>.description.txt`. Without that file the card draws no summary at all, because wording a clause
  here would be a paraphrase.
* **Not drawn** - the game's real icons and font. Icons are flat glyphs drawn here, picked by the icon name Eco
  writes (person, coin, district, species, account, requirements, title, and one for any event). Up to 4
  sections and 40 rows per panel are drawn, and the rest are counted.
* **Cache** - each rendered image is kept per key and file mtime, and served with a five minute `Cache-Control`.
* **Where the text comes from** - the deploy repo's `eco_law_sync.py` copies each `Description` from a
  `/api/v1/laws` dump of the catalog laws imported on a test world. A gap in the game's text (a missing space, an
  account the world never resolved) is fixed in that dump, never patched here.
* **The /laws page** - the same mount also carries eco-ops `variants.yaml` and one `<key>.card.svg` per law, drawn by eco-ops
  `scripts/law-render/render_law.py` when the deploy copies the catalog. `law_catalog.py` serves each law's title, triggers,
  conditions, effects and text as `/preview/laws.json`, never its credits, sources or counts, and the card as `/laws/<key>.svg`, plus `/laws/<key>.png` rasterized from it for Discord (COI-5709).
* **Tests** - `tests/mcp/test_law_card.py` runs on a made-up law, never on a real server's.
  `tests/mcp/test_law_summary_text.py` is the acceptance bar: the text the card lays out equals the Description
  with its markup stripped.

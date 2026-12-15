# Law card

`GET /og/law.png?key=<name>` draws a law like the in-game law window: a Triggers panel, then an If and a Then
panel per IfThenBlock, nested the way the game nests rows. `src/eco_mcp_app/law_card.py` reads one Law file
written by EcoCivicsImportExportMod (`/civics export`), and draws flat shapes in Roboto with no art or font from
the game files. Every image ends in a footer saying **rendered from the law file**, because it is drawn from
the file and is not a capture. A real capture takes precedence wherever one exists.

* **Where the files come from** - the deployment mounts a directory of `<key>.json` files and sets
  `ECO_LAW_CIVICS_DIR`. The files are not in this repository, which is public. Unset, or no such key, is a 404.
* **Key** - lowercase words joined by single dashes, matched before it touches a path. A file that is not a Law
  (an election, a demographic, a constitution) is a 404, and so is one over 1 MB.
* **Shape read** - `properties.Sections[]` with `Title`, `UserDescription`, `Triggers[]` (`Trigger`, `Configs[]`)
  and `IfThenBlocks[]` (`If.List`, `Comparison`, `Then` as one action or a list). A block with no conditions
  after the first is the game's Else. A property it does not know still becomes a row.
* **Not drawn** - the game's plain-language summary lines above the panels, the icons, and the game's font. Up
  to 4 sections and 40 rows per panel are drawn, and the rest are counted.
* **Cache** - each rendered image is kept per key and file mtime, and served with a five minute `Cache-Control`.
* **Tests** - `tests/mcp/test_law_card.py` runs on a made-up law, never on a real server's.

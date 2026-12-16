# Laws section

The site lists every law the deployment mounts, each with the game's own text to select and copy and the card from [law-card](law-card.md). Text comes first and the picture sits beside it, because a widget that is only an image cannot be copied.

* **Pages** - `/laws` lists every law: title, the game's first clause, term chips, and the card as a thumbnail. `/law?key=<key>` shows one law: a Copy text button, each section's title, note and clauses as selectable text, and the card labelled "rendered from the law file". `/laws` is indexed and `/law` is not, like `/item`.
* **API** - `GET /api/laws` returns `{laws: [{key, title, sections, summary, terms}]}` and `GET /api/laws/{key}` returns `{key, title, sections: [{title, note, lines}], terms, text, has_text}`. A key is looked up among the scanned files, so it cannot name a path. An unset or empty directory lists nothing and never errors.
* **Where the words come from** - `law_catalog.py` reads the directory `ECO_LAW_CIVICS_DIR` names: `<key>.json` Law exports (files that are not Laws, such as an election, are skipped) and the game's verbatim `<key>.description.txt`. `law_text.py` parses that markup, so clause order and wording are Eco's. `terms` are the icon-bearing names in those clauses, in order.
* **Eco's words or nothing** - a law with no description file has `has_text: false`, no summary, and a page that says the game's text is not published yet. Nothing is worded here.
* **Link previews** - a shared `/law?key=` link names that law and points `og:image` at `/og/law.png?key=`. Other routes keep the manifest's words.
* **Cache** - the catalog is re-read only when a file's name, mtime or size changes, and responses carry the five minute card `Cache-Control`.
* **Not here** - the law files. They are mounted by deploy, and this repository is public, so its tests run on made-up laws only.

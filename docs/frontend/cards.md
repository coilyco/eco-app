# Text sits in cards

The rule for every page of the site (COI-4785): **only a big short heading sits on the plain
background**, meaning the page's `h1` and its section `h2`s. Paragraphs, lists, rows, numbers,
captions, "loaded N ago" lines, controls, and empty, loading and offline states sit in a card.

## Using it

* **One component** - `frontend/src/components/Card.tsx`. `as` picks the element or a router
  `Link`. The one surface colour is the `--card` token, in `frontend/src/index.css`.
* **A section** - the `h2` stays outside, and its content goes in a `Card`.
* **Comparable things** - recipes, returns, stats and directory tiles are cards of their own, side
  by side, straight under the heading. Do not wrap them in another card.
* **A card inside a card** draws as an inset, which suits a note or a stat inside a panel.
* **A bordered thing that is not a `Card`** (a pill, a dropdown, a warning row) paints
  `var(--k-content)`, never `--card` or a literal `var(--k-ground)`, or it vanishes into the card
  around it. A container painting `--k-surface` hands `--k-ground` down as `--k-content`, and the
  legacy `.card` sets the same. No test sees this, so look.
* **A card with nothing in it** hides itself.
* **Small print stays out of headings.** A count or a basis goes in the card below the `h2`.

## The check

`frontend/src/test/looseText.ts` lists every text node and control under `main.content` that has
no `Card`, `h1` or `h2` above it, and any small print inside a heading. `src/test/setup.ts` runs it
on every DOM change in every test, so any page state a test renders is held to the rule.
`src/test/cards.test.tsx` states the rule itself.

It reads structure, not paint: jsdom loads no CSS. Look at a layout change in a browser, at 320px
as well as wide.

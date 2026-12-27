# Price search

Every page carries one search box that reaches a page for any item or tag, traded this cycle or not (COI-4518).

## Where it lands

Enter goes to `/find?q=<words>`. One clear answer redirects, so "back" returns to where the question was asked.

* An item goes to its [item page](item-pages.md).
* A tag goes to `/tag?id=<tag>`, which lists each member with its usual price and its cheapest shelf price now.
* Words that name both, such as "hewn log", list the two.
* Anything else lists partial matches.

Arrowing into a suggestion skips `/find` and opens the page.

## Who decides what a word means

`price_by_stage` owns every word: items (plurals, shorthand such as `au3`, bare metals, aliases), tags and asking words (COI-4522). The box sends the words as typed to `/preview/price_by_stage.json`, so the site and the MCP tool agree. The answer is one of:

* an item, which redirects to its page. It carries `alsoTag` when the words also name a tag, as "hewn log" does, and the box then lists the two.
* a tag (`kind: "tag"`), which redirects to `/tag?id=<tag>`. The same answer holds the members and their usual prices, for the tool's callers.
* no match, with `candidates` when 2 to 5 names hold the word. Anything else lists partial matches.

The server reads tags from the recipe graph, mods included. A tag whose members mostly share a last word is also known by it, so `Wood` answers to "wood log". Asking words are stripped from the two ends only: "how much is a birch log worth" asks about "birch log", and a trailing "tag" picks the tag over a same-named item. Code: `src/eco_mcp_app/tag_words.py`.

The frontend keeps only the catalog (`lib/itemSearch.ts`) for **suggestions**, a filter over names while typing, and for the members a tag page lists. With the resolver down, the box says so and lists the names it can filter.

The graph loads on first focus, never for a reader who only passes by.

## Tag prices

Each member costs one `/preview/item.json` read, four at a time. The first 100 members load, then the rest on request, because the broadest tags hold over a thousand. A read that fails marks its own row unavailable.

## Tag links and capitals

Each item page lists its tags under the name, narrowest first, and every tag
ingredient slot links to that tag's page (COI-4532).

Every page that reads a name from its URL takes any capitals: `/item`, `/tag`,
`/recipe`, `/recipes?ingredient=`, the `/uses` pages and `shop-check?store=`.
It rewrites the URL to the game's id (`wheat` becomes `WheatItem` where a page
keys on the class id), and an exact match wins. The tags and the spelling come
from the whole recipe graph, about 190 KB compressed, which a page loads beside
its content rather than waiting on it.

## The tag price

`/tag` leads with the median and range of its members' typical past cycle
prices, and the cheapest member on a shelf now with its store (COI-4532). A
price in one store's own credit is left out of the median, since there is no
exchange rate to average it with. A tag over 100 items adds up the first 100
until "Show all" is pressed, and says so.

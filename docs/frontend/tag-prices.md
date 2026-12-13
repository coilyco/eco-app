# Tag prices

A tag page answers "what is a Crop worth" from one read, `/preview/tag-prices.json?tag=<tag>` (COI-4532). It replaced one item read per member, which took 8 to 20 seconds on a cold load.

## What each member carries

* **Usual price** - `norm`, the same historical norm every listed price carries ([price-norms.md](price-norms.md)).
* **On sale now** - the cheapest offer, the stock and the stores, from the live shelf only. A past trade price is not stock. Buy orders, empty shelves and zero prices do not count.

Offers match a member by exact item id, so Corn does not count Charred Corn. The item page's own shelf still matches by substring (COI-4537).

`live` is false when the shelves could not be read. The page then says the stock is unknown rather than sold out.

## Order

Members on a shelf come first, cheapest first at face value, then the rest in name order (COI-4723). Alphabetically, a broad tag's few stocked items hid among hundreds, some past the first 100. With nothing on sale, or the shelves unread, it is one list by name.

## Who reads it

The tag page (`pages/Tag.tsx`) and the tag's link preview, so the two cannot disagree. The page asks for it first and draws the headline from it alone, ahead of the recipe catalog that lists the members.

## See also

* [item-search.md](item-search.md) - how a search reaches a tag.
* [link-previews.md](link-previews.md) - the preview cards.

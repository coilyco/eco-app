"""Every member of one tag, priced in one read (`/preview/tag-prices.json`, COI-4532).

The tag page used to read one item pivot per member, which took 8 to 20 seconds.
It needs two numbers per member: the usual price, which the norms hold, and what
is on the live shelves now. Members match offers by exact item id, so Corn does
not count Charred Corn. docs/frontend/tag-prices.md.
"""

from __future__ import annotations

import re
from typing import Any

import httpx
from cachetools import TTLCache

from .crafting import _normalize_admin_base, prettify_eco_name
from .logistics import ShelfOffer, _fetch_live_offers
from .recipes import RecipeIndex, load_recipe_index
from .trades import DEFAULT_CACHE_TTL_S

_shelf_cache: TTLCache[str, list[ShelfOffer]] = TTLCache(maxsize=16, ttl=DEFAULT_CACHE_TTL_S)


def recipe_parts(index: RecipeIndex) -> set[str]:
    """Every item a recipe names as a part, skills and tag slots left out."""
    return {
        part.item
        for recipe in index.recipes
        for part in (recipe.product, *recipe.byproducts, *recipe.ingredients)
        if not part.is_tag and not part.item.endswith("Skill")
    }


def tag_items(index: RecipeIndex, parts: set[str], name: str) -> dict[str, str]:
    """The tag's priced items by id, named as the page's catalog names them."""
    # The page's rule (lib/itemSearch.ts): a member is a recipe part or ends in Item.
    # A tag can list a world object beside its item, and that has no price.
    return {
        i: prettify_eco_name(i)
        if i in parts
        else re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", i.removesuffix("Item"))
        for i in index.tags[name]
        if i in parts or i.endswith("Item")
    }


def members_of(tag: str) -> tuple[str, dict[str, str]] | None:
    """The tag's own spelling and its items' names, whatever capitals it was asked in."""
    index = load_recipe_index()
    name = tag if tag in index.tags else None
    name = name or next((t for t in index.tags if t.lower() == tag.lower()), None)
    if name is None:
        return None
    items = tag_items(index, recipe_parts(index), name)
    return (name, items) if items else None


async def _live_shelf(base_url: str | None, api_key: str | None) -> list[ShelfOffer]:
    """What is for sale now. A past trade price is not stock, so history stays out."""
    base = _normalize_admin_base(base_url)
    hit = _shelf_cache.get(base)
    if hit is not None:
        return hit
    async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=5.0)) as http:
        offers, _, _ = await _fetch_live_offers(http, base, api_key)
    if offers:
        _shelf_cache[base] = offers
    return offers


async def fetch_tag_prices(
    tag: str, base_url: str | None = None, api_key: str | None = None
) -> dict[str, Any] | None:
    """One row per member: its cheapest offer on sale, the stock, and the stores."""
    found = members_of(tag)
    if found is None:
        return None
    name, items = found
    shelf = await _live_shelf(base_url, api_key)
    selling: dict[str, list[ShelfOffer]] = {}
    for offer in shelf:
        if offer.side == "sell" and offer.price > 0 and offer.quantity > 0:
            selling.setdefault(offer.item, []).append(offer)

    members: list[dict[str, Any]] = []
    for item, label in items.items():
        offers = selling.get(item, [])
        low = min(offers, key=lambda o: o.price, default=None)
        members.append(
            {
                "item": item,
                "name": label,
                "offer": low
                and {
                    "price": round(low.price, 4),
                    "currency": low.currency,
                    "store": low.store_label,
                },
                "quantity": round(sum(o.quantity for o in offers), 2),
                "stores": sorted({o.store_label for o in offers}),
            }
        )
    return {"view": "tagPrices", "tag": name, "live": bool(shelf), "members": members}


def _clear_cache() -> None:
    """Test hook."""
    _shelf_cache.clear()

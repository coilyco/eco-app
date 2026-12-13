"""Shared typed contracts for public REST and MCP operations."""

from __future__ import annotations

import json
import math
from collections.abc import Awaitable, Callable
from typing import Any

from mcp.types import CallToolResult, TextContent, ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field, RootModel

from .dual_routes import DualRouteRegistry, DualRouteResult

ToolInvoker = Callable[[str, dict[str, Any]], Awaitable[CallToolResult]]

READ_ONLY_ANNOTATIONS = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=True,
)


class ServerInput(BaseModel):
    """Select an Eco server, or use the configured default."""

    model_config = ConfigDict(extra="forbid")

    server: str | None = Field(
        default=None,
        description="Eco server as a host, host:port, or full URL.",
    )


LIMIT_DESCRIPTION = (
    "Maximum detail rows to return per unbounded list. Defaults to a slice that "
    "keeps a no-argument call inside an MCP client's response cap; the summary and "
    "aggregate fields always cover every row regardless. 0 means no limit - the SPA "
    "uses that, an MCP caller should not."
)


class BoundedServerInput(ServerInput):
    """A server selector whose detail arrays are bounded by default.

    Six tools returned 60-220 KB on a no-argument call and were truncated by
    the client, most with no parameter available to bound the payload, so there
    was no caller-side workaround at all (#256).
    """

    limit: int = Field(default=50, ge=0, description=LIMIT_DESCRIPTION)


# A default get_stores call has to fit a 16 KB tool-result bound. Five rows with
# two nested entries each measured 11.5 KB on Cycle 14 (teable:coilyco/eco-app#8354).
STORES_ROW_LIMIT = 5
STORES_NESTED_LIMIT = 2
# Whole filtered rows ran to 27 KB, so any bounded call is also held to this,
# leaving room for the markdown block under 16 KB (teable:coilyco/eco-app#8359).
STORES_MAX_JSON_BYTES = 13_000


class StoresInput(ServerInput):
    """Select an Eco server, bound the directory, or filter it to whole rows."""

    limit: int = Field(default=STORES_ROW_LIMIT, ge=0, description=LIMIT_DESCRIPTION)
    store: str | None = Field(
        default=None,
        description=(
            'Optional store name as its owner gave it ("Fern & Co"), or part of the owner\'s '
            "name, or a trader's name. Matching rows come back whole, and a store named "
            "outright adds `reply`: who owns it."
        ),
    )
    item: str | None = Field(
        default=None,
        description=(
            "Optional case-insensitive part of an item name a store or trader trades. "
            "Matching rows come back whole."
        ),
    )


class TradesInput(BoundedServerInput):
    """Select an Eco server, bound the ledger rows, or filter them to one item."""

    item: str | None = Field(
        default=None,
        description=(
            "Optional item word. Resolved like price_by_stage's item: a name, an Eco id, "
            "a plural, a bare metal such as iron, or upgrade shorthand such as bu3 or "
            "'iron at au3' (the stage part is dropped, trades have none). Filters the "
            "whole ledger before `limit` applies, and the top buyers, sellers and item "
            "totals then describe that item only."
        ),
    )
    store: str | None = Field(
        default=None,
        description=(
            "Optional store name, as players write it, or its owner's handle. Returns only "
            "that store's trades, matched to the live store list by where the trade happened. "
            "A name a word or a letter off the real one is answered as the closest store, "
            "or the closest names are listed."
        ),
    )
    days: float | None = Field(
        default=None,
        gt=0,
        # A caller filling arguments from a vocabulary sends the count as a string.
        json_schema_extra={
            "anyOf": [
                {"type": "number", "exclusiveMinimum": 0},
                {"type": "string", "pattern": "^[0-9]+$"},
                {"type": "null"},
            ]
        },
        description=(
            "Optional count of server days back from the newest trade on record, as in 'the "
            "last 2 days' or 'this week' (7). Not with since_day."
        ),
    )
    since_day: float | None = Field(
        default=None,
        ge=0,
        description="Optional first server day to include. Leave out for the whole ledger.",
    )
    until_day: float | None = Field(
        default=None,
        ge=0,
        description="Optional last server day to include. Leave out for up to the newest trade.",
    )


class CurrencyInput(BoundedServerInput):
    """Select an Eco server and optionally one currency."""

    currency: str | None = Field(
        default=None,
        description="Optional case-insensitive currency name.",
    )


class TradeInput(BoundedServerInput):
    """Select an Eco server and optional market filters, bounded.

    Bounded because `markets` grows with the number of distinct traded items
    and the logistics arrays with the number of stores (#6076).
    """

    item: str | None = Field(
        default=None,
        description="Optional case-insensitive Eco item filter.",
    )
    currency: str | None = Field(
        default=None,
        description="Optional case-insensitive currency name.",
    )


class FindTradeInput(TradeInput):
    """`find_trade`'s filters: TradeInput plus the named-store query (COI-758)."""

    # None lets the handler pick the default: a few overview rows when no filter
    # is set, the ordinary slice otherwise (COI-3373).
    limit: int | None = Field(  # type: ignore[assignment]
        default=None,
        ge=0,
        description=(
            "Leave unset. Without a store this returns only the cheapest rows of each board, "
            "never the whole server: ask by item or store for more. The SPA passes 0 for "
            "every row over REST."
        ),
    )

    store: str | None = Field(
        default=None,
        description=(
            "Optional case-insensitive part of a store's name or its owner's handle, such "
            "as a shop name or a player. Returns that store's whole shelf: the items it "
            "sells and buys, stock quantity and price per line, owner, and currency, free "
            "and negative-price lines included with their real price. A "
            "name that matches no store but is a word swapped or a letter off one is answered "
            "as that store, or lists the closest names. A name near nothing returns an "
            "explicit no-match, not an empty shelf. A store name often holds item words "
            "such as food, so a question naming a shop sets store, never item."
        ),
    )


class JsonObjectOutput(RootModel[dict[str, Any]]):
    """A JSON object produced by an established Eco domain report."""


def register_json_route(
    registry: DualRouteRegistry,
    invoke: ToolInvoker,
    *,
    name: str,
    title: str,
    description: str,
    rest_path: str | None,
    input_model: type[BaseModel],
) -> None:
    """Register a read-only operation whose established output is a JSON object.

    `rest_path=None` keeps the MCP tool and builds no dedicated REST route.
    """
    decorator = registry.register(
        name=name,
        title=title,
        description=description,
        rest_path=rest_path,
        rest_method="GET",
        input_model=input_model,
        output_model=JsonObjectOutput,
        annotations=READ_ONLY_ANNOTATIONS,
    )

    async def handler(request: BaseModel) -> DualRouteResult[JsonObjectOutput]:
        arguments = request.model_dump(mode="json", exclude_none=True)
        result = await invoke(name, arguments)
        text, payload, is_error = extract_result(result)
        return DualRouteResult(
            text=text,
            payload=JsonObjectOutput(payload),
            is_error=is_error,
            rest_status=502 if is_error else 200,
        )

    decorator(handler)


def extract_result(result: CallToolResult) -> tuple[str, dict[str, Any], bool]:
    """Extract the shared readable and JSON blocks from an established tool result."""
    text_blocks = [block.text for block in result.content if isinstance(block, TextContent)]
    text = text_blocks[0] if text_blocks else "Eco operation completed."
    payload: Any = result.structuredContent
    if not isinstance(payload, dict):
        for block in text_blocks[1:]:
            try:
                candidate = json.loads(block)
            except (TypeError, ValueError):
                continue
            if isinstance(candidate, dict):
                payload = candidate
                break

    is_error = bool(result.isError)
    if not isinstance(payload, dict):
        text = "Eco operation could not produce structured output."
        payload = {
            "view": "error",
            "message": "Structured output was unavailable.",
        }
        is_error = True
    elif is_error and "error" not in payload:
        payload = {
            **payload,
            "error": payload.get("message", "Eco operation failed."),
        }
    return text, _json_safe(payload), is_error


def _json_safe(value: Any) -> Any:
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    return value

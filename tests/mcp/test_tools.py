"""Exercise the tool surface end-to-end through the MCP server."""

from __future__ import annotations

from typing import Any

import mcp.types as mt
import pytest

from eco_mcp_app.server import (
    DISABLED_TOOLS,
    build_server,
)


@pytest.mark.asyncio
async def test_list_tools_advertises_all_tools() -> None:
    mcp = build_server()
    handler = mcp.request_handlers[mt.ListToolsRequest]
    result = await handler(mt.ListToolsRequest(method="tools/list"))
    names = {tool.name for tool in result.root.tools}
    assert names == {
        "get_server_status",
        "get_species",
        "explain_item",
        "get_crafting_atlas",
        "get_world",
        # The mod inventory scavenged from the retired /admin MCP.
        "get_mods",
        "get_trades",
        "get_market",
        "get_stores",
        "get_progression",
        "find_trade",
        "get_government",
        "get_civics",
        "get_region",
        "get_climate",
        "get_currency",
        # The Eco Gnome recipe/cost plane.
        "get_recipes",
        "price_recipe",
        # Per-stage median price for one item.
        "price_by_stage",
    }


# --- response-cap bounding -------------------------------------------


def test_bound_rows_truncates_and_says_so() -> None:
    """Silent truncation reads as "covered everything" when it did not."""
    from eco_mcp_app.server import _bound_rows

    payload: dict[str, Any] = {"trades": list(range(500)), "warnings": []}
    _bound_rows(payload, 50, "trades")
    assert payload["trades"] == list(range(50))
    assert any("showing 50 of 500 rows" in w for w in payload["warnings"])
    assert any("a larger limit shows more rows" in w for w in payload["warnings"])


def test_truncation_hints_never_steer_model_callers_to_limit_zero() -> None:
    """A model caller that follows a limit=0 hint pulls the whole population and
    overruns its client's cap mid-JSON (COI-6074). Every hint narrows instead."""
    from eco_mcp_app.server import (
        _bound_nested_rows,
        _bound_rows,
        _bound_section_rows,
        _fit_directory,
        _shorten_directory_lists,
        _thin_series,
    )

    rows: dict[str, Any] = {"trades": list(range(500))}
    _bound_rows(rows, 50, "trades")
    nested: dict[str, Any] = {"groups": [{"key": "a", "players": list(range(30))}]}
    _bound_nested_rows(nested, 5, "groups", "players")
    section: dict[str, Any] = {"players": {"onlineNames": list(range(30))}}
    _bound_section_rows(section, 5, "players", "onlineNames")
    series: dict[str, Any] = {"population": list(range(1000))}
    _thin_series(series, 10, "population")
    store = {"name": "s", "topItems": list(range(20)), "topCounterparties": list(range(20))}
    directory: dict[str, Any] = {"stores": [dict(store) for _ in range(40)], "traders": []}
    _shorten_directory_lists(directory, 3)
    _fit_directory(directory, 500)

    hints = {
        "rows": (rows, "a larger limit shows more rows"),
        "nested": (nested, "a larger limit shows more rows"),
        "section": (section, "a larger limit shows more rows"),
        "series": (series, "a larger limit keeps more samples"),
        "directory": (directory, "pass store or item"),
    }
    for name, (payload, expected) in hints.items():
        warnings = payload["warnings"]
        assert warnings, name
        assert all("limit=0" not in w for w in warnings), (name, warnings)
        assert any(expected in w for w in warnings), (name, warnings)


def test_bound_rows_leaves_short_lists_and_limit_zero_alone() -> None:
    from eco_mcp_app.server import _bound_rows

    short: dict[str, Any] = {"trades": [1, 2, 3]}
    _bound_rows(short, 50, "trades")
    assert short["trades"] == [1, 2, 3]
    assert "warnings" not in short

    unbounded: dict[str, Any] = {"trades": list(range(500))}
    _bound_rows(unbounded, 0, "trades")
    assert len(unbounded["trades"]) == 500


def test_resolve_limit_reads_strings_and_rejects_junk() -> None:
    """REST query params arrive as strings; a bad value falls back to default."""
    from eco_mcp_app.server import _resolve_limit

    assert _resolve_limit({}) == 50
    assert _resolve_limit({"limit": 10}) == 10
    assert _resolve_limit({"limit": "10"}) == 10
    assert _resolve_limit({"limit": 0}) == 0
    assert _resolve_limit({"limit": -5}) == 0
    assert _resolve_limit({"limit": "nonsense"}) == 50


def test_downsample_preserves_shape_and_endpoints() -> None:
    """A head slice would report day one and call it the trend."""
    from eco_mcp_app.server import _downsample

    points = [{"day": i, "value": i * 2} for i in range(1000)]
    thinned, was_thinned = _downsample(points, 10)
    assert was_thinned is True
    assert len(thinned) == 10
    assert thinned[0] == points[0]
    assert thinned[-1] == points[-1]
    assert thinned[5]["day"] > 400
    assert [p["day"] for p in thinned] == sorted(p["day"] for p in thinned)


def test_downsample_leaves_short_series_untouched() -> None:
    from eco_mcp_app.server import _downsample

    points = [{"day": i} for i in range(10)]
    thinned, was_thinned = _downsample(points, 120)
    assert was_thinned is False
    assert thinned == points


@pytest.mark.asyncio
async def test_disabled_tools_are_unlisted_and_refused() -> None:
    mcp = build_server()
    list_handler = mcp.request_handlers[mt.ListToolsRequest]
    listed = await list_handler(mt.ListToolsRequest(method="tools/list"))
    assert not DISABLED_TOOLS & {tool.name for tool in listed.root.tools}
    call = mcp.request_handlers[mt.CallToolRequest]
    for name in sorted(DISABLED_TOOLS):
        result = await call(
            mt.CallToolRequest(
                method="tools/call", params=mt.CallToolRequestParams(name=name, arguments={})
            )
        )
        assert result.root.isError is True
        assert result.root.content[0].text == f"{name} is disabled until it is fixed."

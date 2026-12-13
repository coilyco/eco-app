"""get_stores by a store's given name, and the one-line owner answer (COI-3407)."""

from __future__ import annotations

import json
from typing import Any

import mcp.types as mt
import pytest

from eco_mcp_app import server as eco_server
from eco_mcp_app.reply_templates import REPLY_TEMPLATES, render_reply
from eco_mcp_app.server import build_server
from eco_mcp_app.store_match import RosterStore, StoreMatch, missing_reply, resolve_stores
from eco_mcp_app.store_owner import narrow_to_roster, owner_reply

ROSTER = [
    RosterStore(name="Fern & Co", owner="Mossbank", location="10,20,30"),
    RosterStore(name="Quill Corner", owner="Tamsin", location="40,50,60"),
    RosterStore(name="Quill Annex", owner="Odalys", location="70,80,90"),
]


def _payload() -> dict[str, Any]:
    return {
        "stores": [
            {
                "storeKey": "10,20,30|9",
                "label": "Mossbank's Store Block",
                "owner": "Mossbank",
                "tradeCount": 1204,
                "lastDay": 27.46,
            },
            {
                "storeKey": "40,50,60|8",
                "label": "Tamsin's Store Block",
                "owner": "Tamsin",
                "tradeCount": 3,
                "lastDay": 12.0,
            },
        ],
        "traders": [{"name": "Mossbank"}, {"name": "Tamsin"}],
        "warnings": [],
    }


def test_a_given_name_finds_the_history_row_by_location_not_by_label() -> None:
    payload = _payload()

    match = narrow_to_roster(payload, "fern & co", ROSTER)

    assert [r["owner"] for r in payload["stores"]] == ["Mossbank"]
    assert [t["name"] for t in payload["traders"]] == ["Mossbank"]
    assert [s.name for s in match.matched] == ["Fern & Co"]


def test_the_owner_is_named_with_the_store_s_own_trade_count() -> None:
    payload = _payload()
    match = narrow_to_roster(payload, "Fern & Co", ROSTER)

    assert owner_reply(match, payload) == (
        "Fern & Co is owned by Mossbank. 1,204 trades on record, the latest on day 27."
    )


def test_a_named_store_with_no_history_row_names_its_owner_and_claims_nothing_more() -> None:
    payload: dict[str, Any] = {"stores": [], "traders": [], "warnings": []}
    match = narrow_to_roster(payload, "Quill Corner", ROSTER)

    assert owner_reply(match, payload) == "Quill Corner is owned by Tamsin."


def test_two_stores_matching_one_name_get_no_reply_for_the_model_to_settle() -> None:
    payload = _payload()
    match = narrow_to_roster(payload, "Quill", ROSTER)

    assert len(match.matched) == 2
    assert owner_reply(match, payload) is None


def test_a_near_name_is_not_answered_as_if_it_were_exact() -> None:
    payload = _payload()
    match = narrow_to_roster(payload, "Fern and Co.", ROSTER)

    assert match.resolved_from
    assert owner_reply(match, payload) is None


def test_a_name_no_store_has_leaves_the_payload_for_the_old_filter() -> None:
    payload = _payload()

    match = narrow_to_roster(payload, "Nowhere Emporium", ROSTER)

    assert not match.matched
    assert len(payload["stores"]) == 2
    assert owner_reply(match, payload) is None


def test_the_get_stores_template_renders_the_reply_and_skips_a_null() -> None:
    template = REPLY_TEMPLATES["get_stores"]

    assert render_reply(template, {"reply": "Fern & Co is owned by Mossbank."}, {"store": "x"})
    assert render_reply(template, {"reply": None}, {"store": "x"}) is None


@pytest.mark.asyncio
async def test_get_stores_by_given_name_carries_the_owner_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _Directory:
        def to_dict(self) -> dict[str, Any]:
            return _payload()

    async def _fetch(**_: Any) -> _Directory:
        return _Directory()

    async def _roster(*_: Any) -> list[RosterStore]:
        return ROSTER

    monkeypatch.setattr(eco_server, "fetch_directory", _fetch)
    monkeypatch.setattr(eco_server, "live_roster", _roster)
    monkeypatch.setattr(eco_server, "directory_markdown", lambda _d: "stub")
    handler = build_server().request_handlers[mt.CallToolRequest]

    result = await handler(
        mt.CallToolRequest(
            method="tools/call",
            params=mt.CallToolRequestParams(name="get_stores", arguments={"store": "Fern & Co"}),
        )
    )

    payload = json.loads(result.root.content[-1].text)
    assert payload["reply"].startswith("Fern & Co is owned by Mossbank.")
    assert [r["owner"] for r in payload["stores"]] == ["Mossbank"]


def test_a_near_miss_names_the_closest_stores_and_drops_an_at_sign() -> None:
    match = StoreMatch(matched=[], suggestions=[(0.7, ROSTER[1]), (0.7, ROSTER[2])])

    assert missing_reply("@everyone  quil", match, ROSTER) == (
        'No store or trader named "everyone quil" is on the live store list or in the trade '
        "record. Closest names: Tamsin's Quill Corner, Odalys's Quill Annex."
    )


@pytest.mark.asyncio
async def test_get_stores_for_a_name_nothing_has_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Directory:
        def to_dict(self) -> dict[str, Any]:
            return _payload()

    async def _fetch(**_: Any) -> _Directory:
        return _Directory()

    async def _roster(*_: Any) -> list[RosterStore]:
        return ROSTER

    monkeypatch.setattr(eco_server, "fetch_directory", _fetch)
    monkeypatch.setattr(eco_server, "live_roster", _roster)
    handler = build_server().request_handlers[mt.CallToolRequest]

    result = await handler(
        mt.CallToolRequest(
            method="tools/call",
            params=mt.CallToolRequestParams(
                name="get_stores", arguments={"store": "Nowhere Emporium"}
            ),
        )
    )

    payload = json.loads(result.root.content[-1].text)
    assert payload["reply"].startswith('No store or trader named "Nowhere Emporium"')
    assert result.root.content[0].text.startswith(payload["reply"])
    assert payload["stores"] == []


@pytest.mark.parametrize("query", ["Tamsin's Store", "tamsins store"])
def test_the_name_trade_history_gives_a_store_finds_its_owners_store(query: str) -> None:
    assert [s.name for s in resolve_stores(query, ROSTER).matched] == ["Quill Corner"]


@pytest.mark.parametrize("query", ["Tamsin's Wood Cart", "the Mossbank shop"])
def test_a_query_naming_a_known_player_is_never_called_missing(query: str) -> None:
    assert missing_reply(query, StoreMatch(matched=[]), ROSTER) is None


def test_a_history_row_with_no_location_joins_its_owners_only_store() -> None:
    payload: dict[str, Any] = {
        "stores": [{"storeKey": "|9", "owner": "Mossbank", "tradeCount": 5, "lastDay": 1.5}],
        "traders": [],
        "warnings": [],
    }

    match = narrow_to_roster(payload, "Fern & Co", ROSTER)

    assert owner_reply(match, payload) == (
        "Fern & Co is owned by Mossbank. 5 trades on record, the latest on day 1."
    )

"""`/preview/law.json`: a law's plain text by name, repealed laws included (COI-5150)."""

from __future__ import annotations

import httpx
import respx
from starlette.testclient import TestClient

from eco_mcp_app.http_app import create_app
from eco_mcp_app.laws import match_laws
from eco_mcp_app.server import DEFAULT_ECO_BASE_URL

_LAWS_URL = f"{DEFAULT_ECO_BASE_URL}/api/v1/laws"
_DESC = (
    '<style="Header">Section 1</style>\nOn event <style="InfoLight"><link="view:1:-1">'
    '<icon name="ClaimOrUnclaimProperty" type="">'
    "<color=#60FFFFFF>Claim Or Unclaim Property</color></icon>"
    '</link> </style>if on owned land\n then <style="InfoLight">Prevent.</style>'
)
_FEED = [
    {"Id": 10, "Name": "Law", "State": "Removed", "Creator": "a", "Description": _DESC},
    {"Id": 30, "Name": "law ", "State": "Removed", "Creator": "b", "Description": _DESC},
    {"Id": 20, "Name": "Law", "State": "Active", "Creator": "c", "Description": _DESC},
    {"Id": 40, "Name": "Other", "State": "Removed", "Creator": "d", "Description": "x"},
]


def test_match_is_exact_case_insensitive_state_filtered_newest_first() -> None:
    hits = match_laws(_FEED, "LAW", "Removed")

    assert [h["id"] for h in hits] == [30, 10]
    assert hits[0]["text"].startswith("Section 1\nOn event Claim Or Unclaim Property")
    assert "<" not in hits[0]["text"]


def test_no_state_matches_every_state() -> None:
    assert [h["id"] for h in match_laws(_FEED, "Law", None)] == [30, 20, 10]


@respx.mock
def test_route_returns_repealed_law_text() -> None:
    respx.get(_LAWS_URL).mock(return_value=httpx.Response(200, json=_FEED))

    params = {"name": "Law", "state": "Removed"}
    response = TestClient(create_app()).get("/preview/law.json", params=params)

    body = response.json()
    assert response.status_code == 200
    assert body["matchCount"] == 2
    assert body["matches"][0]["text"].endswith("then Prevent.")


def test_route_refuses_blank_name_and_unknown_state() -> None:
    client = TestClient(create_app())

    assert client.get("/preview/law.json").status_code == 400
    assert client.get("/preview/law.json", params={"name": "x", "state": "Gone"}).status_code == 400


@respx.mock
def test_route_maps_upstream_failure_to_502() -> None:
    respx.get(_LAWS_URL).mock(return_value=httpx.Response(500))

    response = TestClient(create_app()).get("/preview/law.json", params={"name": "Law"})

    assert response.status_code == 502

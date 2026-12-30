"""`/preview/labor-board.json`: open orders, each town's gaps, who could fill them (COI-5310)."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from eco_mcp_app import labor_board
from eco_mcp_app.labor_board import build_payload, fetch_labor_board

ORDER = {
    "tableId": 4101,
    "recipe": "Lumber",
    "table": "Carpentry Table",
    "owner": "Haj_Abdallah",
    "laborLeft": 1830,
    "laborTotal": 2400,
    "requiredSkills": [{"name": "Carpentry", "level": 1}],
    "location": {"x": 612, "y": 71, "z": 405},
    "nearestTown": "Riverton",
}


def _spec(name: str, level: int) -> dict[str, Any]:
    return {"name": name, "level": level, "maxLevel": 7}


TOWNS: list[dict[str, Any]] = [
    {
        "name": "Riverton",
        "location": {"x": 640, "y": 70, "z": 400},
        "active": True,
        "citizenCount": 2,
        "citizens": [
            {"name": "thejaxx", "specialties": [_spec("Cooking", 3), _spec("Farming", 2)]},
            {"name": "Niki", "specialties": [_spec("Carpentry", 1)]},
        ],
    },
    {
        "name": "Underground Utopia",
        "location": None,
        "active": False,
        "citizenCount": 1,
        "citizens": [{"name": "reihtnog", "specialties": [_spec("Mining", 4)]}],
    },
]

SKILLS: list[dict[str, Any]] = [
    {
        "player": "thejaxx",
        "roles": ["Active"],
        "specialties": [_spec("Cooking", 3), _spec("Farming", 2)],
    },
    {"player": "Niki", "roles": ["Active"], "specialties": [_spec("Carpentry", 1)]},
    {"player": "reihtnog", "roles": [], "specialties": [_spec("Mining", 4)]},
    {
        "player": "coilysiren",
        "roles": ["Active"],
        "specialties": [_spec("Farming", 5), _spec("Self Improvement", 1)],
    },
    {"player": "Vaenna", "roles": ["Active"], "specialties": [_spec("Cooking", 1)]},
]


def _payload(warnings: list[str] | None = None) -> dict[str, Any]:
    return build_payload([ORDER], TOWNS, SKILLS, warnings if warnings is not None else [])


def _town(payload: dict[str, Any], name: str) -> dict[str, Any]:
    return next(t for t in payload["towns"] if t["name"] == name)


def test_a_town_lists_the_skills_it_lacks_with_who_holds_them() -> None:
    gaps = {g["skill"]: g for g in _town(_payload(), "Riverton")["missing"]}
    assert set(gaps) == {"Mining"}, "Cooking, Farming and Carpentry are held in Riverton"
    assert [h["name"] for h in gaps["Mining"]["holders"]] == ["reihtnog"]
    assert gaps["Mining"]["holders"][0]["town"] == "Underground Utopia"


def test_a_farmer_with_no_town_is_offered_to_the_town_that_lacks_farming() -> None:
    gaps = {g["skill"]: g for g in _town(_payload(), "Underground Utopia")["missing"]}
    farming = gaps["Farming"]
    assert farming["townlessCount"] == 1
    # A player in no town leads the list, since they can move in and a town member cannot.
    assert [h["name"] for h in farming["holders"]] == ["coilysiren", "thejaxx"]
    assert farming["holders"][0]["town"] is None
    assert [h["name"] for h in gaps["Cooking"]["holders"]] == ["Vaenna", "thejaxx"]


def test_the_gaps_put_what_a_townless_player_can_fill_first() -> None:
    order = [g["skill"] for g in _town(_payload(), "Underground Utopia")["missing"]]
    assert order == ["Cooking", "Farming", "Carpentry"]


def test_universal_starter_skills_never_count_as_a_gap() -> None:
    payload = _payload()
    skills = {g["skill"] for t in payload["towns"] for g in t["missing"]}
    assert "Self Improvement" not in skills
    coily = next(p for p in payload["players"] if p["name"] == "coilysiren")
    assert coily["specialties"] == [{"name": "Farming", "level": 5}]
    assert coily["town"] is None


def test_a_player_only_a_town_lists_is_still_a_player() -> None:
    towns = [{**TOWNS[0], "citizens": [{"name": "Ghost", "specialties": [_spec("Baking", 2)]}]}]
    payload = build_payload([], towns, [], [])
    assert payload["players"] == [
        {
            "name": "Ghost",
            "town": "Riverton",
            "active": False,
            "specialties": [{"name": "Baking", "level": 2}],
        }
    ]


def test_orders_pass_through_with_their_skill_levels_and_nulls_intact() -> None:
    bare = {"recipe": "Clay", "table": "Dig", "owner": None, "laborLeft": 90, "laborTotal": 90}
    payload = build_payload([ORDER, bare], TOWNS, SKILLS, [])
    assert payload["orders"][0] == ORDER
    assert payload["orders"][1]["owner"] is None
    assert payload["orders"][1]["requiredSkills"] == []
    assert payload["orders"][1]["location"] is None


def test_a_source_that_did_not_answer_is_marked_unavailable_not_empty() -> None:
    payload = build_payload(None, TOWNS, SKILLS, ["labor-board: HTTP 404"])
    assert payload["available"] == {"orders": False, "towns": True, "skills": True}
    assert payload["orders"] == []
    payload = build_payload([ORDER], None, SKILLS, ["towns: HTTP 500"])
    assert payload["available"]["towns"] is False
    assert payload["towns"] == []


def _client(handler: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.fixture(autouse=True)
def _fresh_cache() -> None:
    labor_board._cache.clear()


async def test_fetch_reads_the_three_routes_with_the_admin_key() -> None:
    seen: list[tuple[str, str | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.path, request.headers.get("x-api-key")))
        body = {
            "/api/v1/labor-board": [ORDER],
            "/api/v1/towns": TOWNS,
            "/api/v1/skills": SKILLS,
        }[request.url.path]
        return httpx.Response(200, json=body)

    payload = await fetch_labor_board("eco.test", "secret", client=_client(handler))
    assert seen == [
        ("/api/v1/labor-board", "secret"),
        ("/api/v1/towns", "secret"),
        ("/api/v1/skills", "secret"),
    ]
    assert payload["warnings"] == []
    assert payload["available"] == {"orders": True, "towns": True, "skills": True}


async def test_a_second_read_inside_the_window_does_not_walk_the_world_again() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json=[])

    http = _client(handler)
    await fetch_labor_board("eco.test", "k", client=http)
    await fetch_labor_board("eco.test", "k", client=http)
    assert calls == 3


async def test_a_route_the_server_lacks_is_a_warning_and_is_not_cached() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if request.url.path == "/api/v1/labor-board":
            return httpx.Response(404)
        return httpx.Response(200, json=[])

    http = _client(handler)
    payload = await fetch_labor_board("eco.test", "k", client=http)
    assert payload["warnings"] == ["labor-board: HTTP 404"]
    assert payload["available"]["orders"] is False
    await fetch_labor_board("eco.test", "k", client=http)
    assert calls == 6, "a partial answer is asked for again, so the mod's install heals the page"

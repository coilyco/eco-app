"""`/preview/eco-info.json` against what DiscordLink's embed showed for one world (COI-5436)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from eco_mcp_app import eco_info
from eco_mcp_app.http_app import create_app

NOW = datetime(2026, 12, 20, 3, 41, tzinfo=UTC)

# /info read 2026-12-20 ~03:40Z. DiscordLink's embed at 03:41Z showed "Day 9 00:21".
INFO: dict[str, Any] = {
    "TimeSinceStart": 692471.0,
    "TimeLeft": 3195528.99,
    "HasMeteor": True,
    "OnlinePlayers": 5,
    "TotalPlayers": 56,
    "OnlinePlayersNames": ["Scuba Steve", "Stevie", "zaylanebula", "yourock17", "thejaxx"],
}
GOVERNMENT: dict[str, Any] = {
    "titles": [
        {"Name": "Riverton Mayor", "OccupantNames": ["yourock17"]},
        {"Name": "Underground Utopia Mayor", "OccupantNames": ["reihtnog"]},
    ],
    "elections": [],
}
STATUS: dict[str, Any] = {
    "players": [
        {"name": "Scuba Steve", "isAdmin": True, "sessionSeconds": 2700},
        {"name": "zaylanebula", "isAdmin": False, "sessionSeconds": 37800},
    ],
    "settlements": [
        {
            "name": "Underground Utopia",
            "activeCitizens": 6,
            "culture": 113.4,
            "leader": "reihtnog",
            "leaderIsAdmin": True,
        },
        {"name": "Riverton", "activeCitizens": 4, "culture": 55.0, "leader": "yourock17"},
    ],
}


def test_the_clock_reads_like_the_game_and_discordlink() -> None:
    assert eco_info.clock(692471.0) == {"day": 9, "time": "00:21", "text": "Day 9 00:21"}
    assert eco_info.clock(0)["text"] == "Day 1 00:00"  # type: ignore[index]
    assert eco_info.clock(None) is None


def test_the_meteor_is_an_absolute_moment_discord_can_count_down_to() -> None:
    m = eco_info.meteor(INFO, NOW)
    assert m is not None
    assert m["impactUnix"] % 60 == 0
    assert abs(m["impactUnix"] - (NOW.timestamp() + 3195528.99)) <= 30
    # Two reads a few seconds apart, with TimeLeft shrinking to match, name the same minute.
    later = datetime.fromtimestamp(NOW.timestamp() + 7, UTC)
    assert eco_info.meteor({**INFO, "TimeLeft": 3195521.99}, later)["impactUnix"] == m["impactUnix"]  # type: ignore[index]
    assert m["discord"] == f"<t:{m['impactUnix']}:R>"
    assert eco_info.meteor({**INFO, "HasMeteor": False}, NOW) is None
    assert eco_info.meteor({**INFO, "TimeLeft": -5}, NOW) is None


def test_without_the_mod_players_and_settlements_still_list_with_nulls() -> None:
    payload = eco_info.to_payload(INFO, GOVERNMENT, None, NOW, [])
    assert payload["playerCount"]["text"] == "5 Online / 56 Total"
    names = [p["name"] for p in payload["onlinePlayers"]]
    assert names == ["Scuba Steve", "Stevie", "thejaxx", "yourock17", "zaylanebula"]
    assert all(p["session"] is None and p["isAdmin"] is None for p in payload["onlinePlayers"])
    assert [p["line"] for p in payload["onlinePlayers"]][:2] == ["Scuba Steve", "Stevie"]
    assert payload["settlements"] == [
        {
            "name": "Riverton",
            "activeCitizens": None,
            "influence": None,
            "leader": "yourock17",
            "leaderLabel": "yourock17",
            "line": "Riverton - leader yourock17",
        },
        {
            "name": "Underground Utopia",
            "activeCitizens": None,
            "influence": None,
            "leader": "reihtnog",
            "leaderLabel": "reihtnog",
            "line": "Underground Utopia - leader reihtnog",
        },
    ]
    assert payload["elections"] == []


def test_the_mod_adds_sessions_admin_tags_citizens_and_influence() -> None:
    payload = eco_info.to_payload(INFO, GOVERNMENT, STATUS, NOW, [])
    steve = next(p for p in payload["onlinePlayers"] if p["name"] == "Scuba Steve")
    assert steve["line"] == "[Admin]Scuba Steve - 00:45"
    zay = next(p for p in payload["onlinePlayers"] if p["name"] == "zaylanebula")
    assert zay["session"] == "10:30" and zay["label"] == "zaylanebula"
    assert payload["settlements"] == [
        {
            "name": "Underground Utopia",
            "activeCitizens": 6,
            "influence": 113,
            "leader": "reihtnog",
            "leaderLabel": "[Admin]reihtnog",
            "line": "Underground Utopia - 6 citizens, 113 influence - leader [Admin]reihtnog",
        },
        {
            "name": "Riverton",
            "activeCitizens": 4,
            "influence": 55,
            "leader": "yourock17",
            "leaderLabel": "yourock17",
            "line": "Riverton - 4 citizens, 55 influence - leader yourock17",
        },
    ]


def test_an_open_election_carries_its_end() -> None:
    gov = {**GOVERNMENT, "elections": [{"Name": "Riverton Mayor", "TimeLeft": 3600}]}
    (row,) = eco_info.elections(gov, NOW)  # type: ignore[misc]
    assert row["endsUnix"] == round((NOW.timestamp() + 3600) / 60) * 60
    assert row["line"] == f"Riverton Mayor - ends <t:{row['endsUnix']}:R>"
    assert eco_info.elections(None, NOW) == []


def test_the_route_serves_what_it_can_and_names_what_failed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def info(_: Any) -> dict[str, Any]:
        return dict(INFO)

    async def government(_: Any) -> dict[str, Any]:
        raise httpx.ConnectTimeout("titles timed out")

    async def status(_: Any) -> dict[str, Any]:
        raise httpx.HTTPStatusError(
            "404", request=httpx.Request("GET", "x"), response=httpx.Response(404)
        )

    monkeypatch.setattr(eco_info, "fetch_eco_info", info)
    monkeypatch.setattr(eco_info, "fetch_eco_government", government)
    monkeypatch.setattr(eco_info, "_fetch_status", status)
    r = TestClient(create_app()).get("/preview/eco-info.json")
    assert r.status_code == 200
    body = r.json()
    assert body["clock"]["text"] == "Day 9 00:21"
    assert body["settlements"] == [] and body["elections"] == []
    assert len(body["warnings"]) == 2


def test_the_route_is_a_502_only_when_info_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    async def info(_: Any) -> dict[str, Any]:
        raise httpx.ConnectError("down")

    async def ok(_: Any) -> dict[str, Any]:
        return {}

    monkeypatch.setattr(eco_info, "fetch_eco_info", info)
    monkeypatch.setattr(eco_info, "fetch_eco_government", ok)
    monkeypatch.setattr(eco_info, "_fetch_status", ok)
    assert TestClient(create_app()).get("/preview/eco-info.json").status_code == 502


def test_the_status_call_sends_the_admin_key(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=STATUS)

    monkeypatch.setattr(eco_info, "_get_admin_token", lambda: "local-key")
    got = asyncio.run(eco_info._fetch_status(None, transport=httpx.MockTransport(handler)))
    assert got == STATUS
    assert seen[0].url.path == "/api/v1/status"
    assert seen[0].headers["X-API-Key"] == "local-key"


def test_a_401_from_the_mod_leaves_its_fields_null(monkeypatch: pytest.MonkeyPatch) -> None:
    async def info(_: Any) -> dict[str, Any]:
        return dict(INFO)

    async def government(_: Any) -> dict[str, Any]:
        return dict(GOVERNMENT)

    unauthorized = httpx.MockTransport(lambda _: httpx.Response(401))
    fetch_status = eco_info._fetch_status

    async def status(server: str | None) -> dict[str, Any]:
        return await fetch_status(server, transport=unauthorized)

    monkeypatch.setattr(eco_info, "_get_admin_token", lambda: None)
    monkeypatch.setattr(eco_info, "fetch_eco_info", info)
    monkeypatch.setattr(eco_info, "fetch_eco_government", government)
    monkeypatch.setattr(eco_info, "_fetch_status", status)
    payload = asyncio.run(eco_info.fetch_eco_info_payload())
    keyless = eco_info.to_payload(INFO, GOVERNMENT, None, NOW, [])
    assert payload["onlinePlayers"] == keyless["onlinePlayers"]
    assert payload["settlements"] == keyless["settlements"]
    assert len(payload["warnings"]) == 1 and "401" in payload["warnings"][0]

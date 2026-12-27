"""Tests for the eco-replay JSON API (issue #27, folded into the SPA in #38).

Covers the `/v1/meta`, `/v1/events`, and `/v1/events/stats` routes over the
mock-data fallback and the dedicated replay-upstream path (respx-stubbed),
including the public-safe unavailable response for bad upstreams. The Jinja
HTML surface was removed in #38 — the browser UI is now the SPA's `/replay`
route consuming these endpoints.
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from eco_replay import main
from eco_replay.main import app


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def test_meta_reports_mock_data(client: TestClient) -> None:
    r = client.get("/v1/meta")
    assert r.status_code == 200
    assert r.json() == {"mockData": main.using_mock()}


def test_events_mock_fallback(client: TestClient) -> None:
    r = client.get("/v1/events")
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == len(main._MOCK_EVENTS)
    assert {"id", "unixTime", "type", "citizen", "body"} <= body["events"][0].keys()


def test_events_filter_by_type(client: TestClient) -> None:
    r = client.get("/v1/events", params={"type": "Login"})
    assert r.status_code == 200
    events = r.json()["events"]
    assert events and all(e["type"] == "Login" for e in events)


def test_stats_mock_fallback(client: TestClient) -> None:
    r = client.get("/v1/events/stats")
    assert r.status_code == 200
    assert r.json() == {"ready": True, "total": len(main._MOCK_EVENTS)}


async def test_jsonl_direct_file_filters_limits_and_skips_partial_tail(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "EcoReplay.jsonl"
    rows = [
        {"id": 1, "unixTime": 100, "gameTime": 10, "type": "Craft", "citizen": "Ava", "body": "{}"},
        {"id": 2, "unixTime": 200, "gameTime": 20, "type": "Vote", "citizen": "Bo", "body": "{}"},
        {"id": 3, "unixTime": 300, "gameTime": 30, "type": "Craft", "citizen": "Ava", "body": "{}"},
    ]
    path.write_text(
        "\n".join(json.dumps(row) for row in rows) + '\nmalformed\n{"id":4,"type":"Craft"',
        encoding="utf-8",
    )
    monkeypatch.setattr(main, "ECO_REPLAY_FILE", str(path))
    monkeypatch.setattr(main, "ECO_REPLAY_UPSTREAM_URL", None)

    events = await main.fetch_events(citizen="Ava", type_="Craft", limit=1)
    stats = await main.fetch_stats()

    assert [event["id"] for event in events] == [3]
    assert stats == {"ready": True, "total": 3}


@respx.mock
async def test_stats_proxies_upstream(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main, "ECO_REPLAY_FILE", None)
    monkeypatch.setattr(main, "ECO_REPLAY_UPSTREAM_URL", "http://fake/api/v1/events")
    monkeypatch.setattr(main, "UPSTREAM_API_KEY", "secret")
    route = respx.get("http://fake/api/v1/events/stats").mock(
        return_value=httpx.Response(200, json={"ready": True, "total": 701})
    )

    result = await main.fetch_stats()

    assert result == {"ready": True, "total": 701}
    assert route.called
    assert route.calls.last.request.headers["X-API-Key"] == "secret"


@respx.mock
async def test_events_proxies_dedicated_upstream(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main, "ECO_REPLAY_FILE", None)
    monkeypatch.setattr(main, "ECO_REPLAY_UPSTREAM_URL", "http://fake/api/v1/events")
    route = respx.get("http://fake/api/v1/events").mock(
        return_value=httpx.Response(200, json={"events": [{"id": 42, "type": "Login"}]})
    )

    result = await main.fetch_events(limit=3)

    assert result == [{"id": 42, "type": "Login"}]
    assert route.called
    assert route.calls.last.request.url.params["limit"] == "3"


@pytest.mark.parametrize("route_path", ["/v1/events", "/v1/events/stats"])
@pytest.mark.parametrize("status_code", [401, 404])
@respx.mock
def test_upstream_http_errors_are_structured_unavailable(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    route_path: str,
    status_code: int,
) -> None:
    monkeypatch.setattr(main, "ECO_REPLAY_FILE", None)
    monkeypatch.setattr(main, "ECO_REPLAY_UPSTREAM_URL", "http://fake/api/v1/events")
    suffix = "/stats" if route_path.endswith("stats") else ""
    respx.get(f"http://fake/api/v1/events{suffix}").mock(return_value=httpx.Response(status_code))

    response = client.get(route_path)

    assert response.status_code == 503
    assert response.json() == {
        "error": {
            "code": "replay_upstream_unavailable",
            "message": "The replay chronicle is temporarily unavailable.",
        }
    }


@pytest.mark.parametrize("route_path", ["/v1/events", "/v1/events/stats"])
@respx.mock
def test_upstream_timeouts_are_structured_unavailable(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    route_path: str,
) -> None:
    monkeypatch.setattr(main, "ECO_REPLAY_FILE", None)
    monkeypatch.setattr(main, "ECO_REPLAY_UPSTREAM_URL", "http://fake/api/v1/events")
    suffix = "/stats" if route_path.endswith("stats") else ""
    respx.get(f"http://fake/api/v1/events{suffix}").mock(side_effect=httpx.ReadTimeout("slow"))

    response = client.get(route_path)

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "replay_upstream_unavailable"


@pytest.mark.parametrize("route_path", ["/v1/events", "/v1/events/stats"])
@respx.mock
def test_malformed_upstream_responses_are_structured_unavailable(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    route_path: str,
) -> None:
    monkeypatch.setattr(main, "ECO_REPLAY_FILE", None)
    monkeypatch.setattr(main, "ECO_REPLAY_UPSTREAM_URL", "http://fake/api/v1/events")
    suffix = "/stats" if route_path.endswith("stats") else ""
    respx.get(f"http://fake/api/v1/events{suffix}").mock(
        return_value=httpx.Response(200, content=b"this is not JSON")
    )

    response = client.get(route_path)

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "replay_upstream_unavailable"


async def test_since_and_before_id_bound_every_source(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "EcoReplay.jsonl"
    path.write_text(
        "\n".join(
            json.dumps({"id": i, "unixTime": i * 100, "type": "Craft", "citizen": "Ava"})
            for i in range(1, 6)
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(main, "ECO_REPLAY_FILE", str(path))

    # `since` keeps unixTime >= since, `beforeId` keeps id < beforeId, as the mod does.
    assert [e["id"] for e in await main.fetch_events(since=300)] == [5, 4, 3]
    assert [e["id"] for e in await main.fetch_events(before_id=3)] == [2, 1]
    assert [e["id"] for e in await main.fetch_events(since=200, before_id=5)] == [4, 3, 2]

    monkeypatch.setattr(main, "ECO_REPLAY_FILE", None)
    monkeypatch.setattr(main, "ECO_REPLAY_UPSTREAM_URL", None)
    assert [e["id"] for e in await main.fetch_events(before_id=3)] == [2, 1]
    assert await main.fetch_events(since=2_000_000_000) == []


@respx.mock
async def test_upstream_gets_since_before_id_and_a_caller_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(main, "ECO_REPLAY_FILE", None)
    monkeypatch.setattr(main, "ECO_REPLAY_UPSTREAM_URL", "http://fake/api/v1/events")
    monkeypatch.setattr(main, "UPSTREAM_API_KEY", "env-key")
    route = respx.get("http://fake/api/v1/events").mock(
        return_value=httpx.Response(200, json={"events": []})
    )

    await main.fetch_events(since=9, before_id=4, api_key="caller-key")

    request = route.calls.last.request
    assert request.url.params["since"] == "9"
    assert request.url.params["beforeId"] == "4"
    assert request.headers["X-API-Key"] == "caller-key"

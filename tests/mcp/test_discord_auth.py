"""Discord staff sign-in as a second way past the /replay gate (COI-4486)."""

from __future__ import annotations

import base64
import hashlib
import time
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from eco_mcp_app import discord_auth, replay_front
from eco_mcp_app.http_app import create_app
from eco_replay import main as replay_main

PASSWORD = "correct-horse"
FEED = "/replay/api/v1/events/stats"
STAFF = "111"
ENV = {
    "DISCORD_OAUTH_CLIENT_ID": "client",
    "DISCORD_OAUTH_CLIENT_SECRET": "secret",
    "DISCORD_GUILD_ID": "999",
    "DISCORD_STAFF_ROLE_ID": STAFF,
    "DISCORD_SESSION_KEY": "ab" * 32,
}
TOKEN_URL = "https://discord.com/api/v10/oauth2/token"
MEMBER_URL = "https://discord.com/api/v10/users/@me/guilds/999/member"


@pytest.fixture(autouse=True)
def gated_mock_source(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(replay_main, "ECO_REPLAY_FILE", None)
    monkeypatch.setattr(replay_main, "ECO_REPLAY_UPSTREAM_URL", None)
    monkeypatch.setattr(replay_front, "_cache", None)
    monkeypatch.setenv("ECO_PAGE_PASSWORD", PASSWORD)
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)
    yield


def _client() -> TestClient:
    # https, or the client never sends the Secure cookies back.
    return TestClient(create_app(), base_url="https://testserver", follow_redirects=False)


def _start(client: TestClient) -> dict[str, str]:
    r = client.get("/auth/discord/login")
    assert r.status_code == 303
    return {k: v[0] for k, v in parse_qs(urlsplit(r.headers["location"]).query).items()}


def _discord(roles: list[str], member_status: int = 200) -> None:
    respx.post(TOKEN_URL).mock(return_value=httpx.Response(200, json={"access_token": "tok"}))
    body = {"roles": roles, "user": {"id": "42"}}
    respx.get(MEMBER_URL).mock(return_value=httpx.Response(member_status, json=body))


def _finish(client: TestClient, state: str) -> httpx.Response:
    return client.get("/auth/discord/callback", params={"code": "c", "state": state})


def test_login_sends_state_and_pkce_to_discord() -> None:
    client = _client()
    query = _start(client)
    assert query["client_id"] == "client"
    assert query["scope"] == "identify guilds.members.read"
    assert query["redirect_uri"] == "https://eco.coilyco.ai/auth/discord/callback"
    assert query["code_challenge_method"] == "S256"
    set_cookie = client.get("/auth/discord/login").headers["set-cookie"].lower()
    for flag in ("httponly", "secure", "samesite=lax", "path=/auth/discord"):
        assert flag in set_cookie


@respx.mock
def test_staff_sign_in_opens_the_feed() -> None:
    client = _client()
    assert client.get(FEED).status_code == 401
    query = _start(client)
    _discord([STAFF, "5"])
    r = _finish(client, query["state"])
    assert (r.status_code, r.headers["location"]) == (303, "/replay")
    assert client.get(FEED).status_code == 200
    assert client.get("/page-auth").json() == {
        "required": True,
        "unlocked": True,
        "discord": True,
    }
    # The verifier sent to Discord is the one whose hash went to the authorize page.
    sent = parse_qs(respx.calls[0].request.content.decode())
    digest = hashlib.sha256(sent["code_verifier"][0].encode()).digest()
    assert base64.urlsafe_b64encode(digest).rstrip(b"=").decode() == query["code_challenge"]
    assert respx.calls[1].request.headers["authorization"] == "Bearer tok"


@respx.mock
@pytest.mark.parametrize(("roles", "status"), [(["5"], 200), ([], 200), ([STAFF], 404)])
def test_anyone_without_the_role_gets_the_front_door(roles: list[str], status: int) -> None:
    client = _client()
    query = _start(client)
    _discord(roles, status)
    r = _finish(client, query["state"])
    assert r.headers["location"] == "/replay?signin=not_staff"
    assert client.get(FEED).status_code == 401


@respx.mock
def test_a_wrong_state_never_reaches_discord() -> None:
    client = _client()
    _start(client)
    r = _finish(client, "forged")
    assert r.headers["location"] == "/replay?signin=failed"
    assert not respx.calls


@respx.mock
def test_a_callback_without_the_state_cookie_fails() -> None:
    query = _start(_client())
    r = _finish(_client(), query["state"])
    assert r.headers["location"] == "/replay?signin=failed"
    assert not respx.calls


@respx.mock
@pytest.mark.parametrize("status", [400, 500])
def test_a_discord_error_refuses(status: int) -> None:
    client = _client()
    query = _start(client)
    respx.post(TOKEN_URL).mock(return_value=httpx.Response(status, json={}))
    assert _finish(client, query["state"]).headers["location"] == "/replay?signin=failed"
    assert client.get(FEED).status_code == 401


def test_the_password_still_opens_the_feed() -> None:
    client = _client()
    assert client.post("/page-auth", json={"password": PASSWORD}).json() == {"ok": True}
    assert client.get(FEED).status_code == 200


@pytest.mark.parametrize("name", list(ENV))
def test_any_missing_setting_turns_discord_off(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    cfg = discord_auth.config()
    assert cfg is not None
    token = discord_auth.session_token(cfg, "42")
    monkeypatch.delenv(name)
    client = _client()
    client.cookies.set(discord_auth.SESSION_COOKIE, token)
    assert client.get(FEED).status_code == 401
    assert client.get("/auth/discord/login").status_code == 404
    assert client.get("/auth/discord/callback").status_code == 404
    assert "discord" not in client.get("/page-auth").json()


@pytest.mark.parametrize("key", ["zz" * 32, "ab" * 8])
def test_an_unusable_session_key_turns_discord_off(
    monkeypatch: pytest.MonkeyPatch, key: str
) -> None:
    monkeypatch.setenv("DISCORD_SESSION_KEY", key)
    assert not discord_auth.enabled()


def test_a_session_expires_and_a_new_key_ends_it(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = discord_auth.config()
    assert cfg is not None
    token = discord_auth.session_token(cfg, "42")
    assert discord_auth.has_session(token)
    later = time.time() + discord_auth.SESSION_MAX_AGE_SECONDS + 1
    assert not discord_auth.has_session(token, now=later)
    user, expires, signature = token.split(".")
    assert not discord_auth.has_session(f"{user}.{int(expires) + 1}.{signature}")
    for junk in ("", "a.b", "a.b.c", "café.1.2", None):
        assert not discord_auth.has_session(junk)
    monkeypatch.setenv("DISCORD_SESSION_KEY", "cd" * 32)
    assert not discord_auth.has_session(token)


def test_a_state_cookie_is_not_a_session() -> None:
    client = _client()
    _start(client)
    client.cookies.set(discord_auth.SESSION_COOKIE, client.cookies[discord_auth.STATE_COOKIE])
    assert client.get(FEED).status_code == 401


@respx.mock
def test_the_front_door_is_public_and_names_no_one(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    feed = tmp_path / "events.jsonl"
    feed.write_text(
        '{"id": 1, "type": "Login", "citizen": "Mira", "unixTime": 1779000100}\n'
        '{"id": 2, "type": "ChatMessage", "citizen": "Mira", "unixTime": 1779000200}\n'
    )
    monkeypatch.setattr(replay_main, "ECO_REPLAY_FILE", str(feed))

    async def info(_server: str | None = None) -> dict[str, object]:
        return {
            "Description": "<color=green>Eco via Sirens</color> Cycle 14",
            "DaysRunning": 3,
            "OnlinePlayers": 2,
            "TotalPlayers": 40,
            "OnlinePlayersNames": ["Mira"],
        }

    monkeypatch.setattr(replay_front, "fetch_eco_info", info)
    r = _client().get("/preview/replay-front.json")
    assert r.status_code == 200
    assert "Mira" not in r.text
    assert r.json() == {
        "cycle": 14,
        "day": 3,
        "playersOnline": 2,
        "playersTotal": 40,
        "replay": {"events": 2, "latestUnixTime": 1779000200, "mockData": False},
    }


def test_the_front_door_survives_an_unreachable_server(monkeypatch: pytest.MonkeyPatch) -> None:
    async def down(_server: str | None = None) -> dict[str, object]:
        raise httpx.ConnectError("down")

    monkeypatch.setattr(replay_front, "fetch_eco_info", down)
    body = _client().get("/preview/replay-front.json").json()
    assert body["cycle"] is None and body["playersOnline"] is None
    assert body["replay"]["mockData"] is True

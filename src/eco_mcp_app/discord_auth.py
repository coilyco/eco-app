"""Discord sign-in as a second way past the /replay gate (COI-4486).

A member of the configured guild who holds the staff role gets a session cookie that
`http_app.ReplayGate` and `GET /page-auth` accept beside the password cookie. With any
of the five `DISCORD_*` variables missing, the sign-in is off and the password alone gates.

The user's own token reads their own roles (`guilds.members.read`), so no bot is needed.
The token is dropped once the role is read. Roles are not re-checked until the session
ends, and a new `DISCORD_SESSION_KEY` ends every session at once.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import secrets
import time
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response

from .server import PUBLIC_SITE_URL

log = logging.getLogger(__name__)

SESSION_COOKIE = "eco_discord_session"
SESSION_MAX_AGE_SECONDS = 7 * 24 * 60 * 60
STATE_COOKIE = "eco_discord_oauth"
STATE_MAX_AGE_SECONDS = 10 * 60
CALLBACK_PATH = "/auth/discord/callback"

_AUTHORIZE_URL = "https://discord.com/oauth2/authorize"
_API = "https://discord.com/api/v10"
_SCOPES = "identify guilds.members.read"
_USER_AGENT = "DiscordBot (https://github.com/coilyco/eco-app, 1.0)"
# Each names what its HMAC is for, so one cookie can never pass as the other.
_SESSION_PURPOSE = "eco-app/discord-session/v1"
_STATE_PURPOSE = "eco-app/discord-oauth-state/v1"


@dataclass(frozen=True)
class Config:
    client_id: str
    client_secret: str
    guild_id: str
    staff_role_id: str
    session_key: bytes


def config() -> Config | None:
    """The sign-in settings, or None unless every one of them is usable."""
    values = [
        os.environ.get(name, "").strip()
        for name in (
            "DISCORD_OAUTH_CLIENT_ID",
            "DISCORD_OAUTH_CLIENT_SECRET",
            "DISCORD_GUILD_ID",
            "DISCORD_STAFF_ROLE_ID",
            "DISCORD_SESSION_KEY",
        )
    ]
    if not all(values):
        return None
    try:
        key = bytes.fromhex(values[4])
    except ValueError:
        return None
    if len(key) < 32:
        return None
    return Config(values[0], values[1], values[2], values[3], key)


def enabled() -> bool:
    return config() is not None


def redirect_uri() -> str:
    # From configuration, never the request's Host, which a caller chooses.
    return f"{PUBLIC_SITE_URL}{CALLBACK_PATH}"


def _sign(key: bytes, purpose: str, payload: str) -> str:
    return hmac.new(key, f"{purpose}:{payload}".encode(), hashlib.sha256).hexdigest()


def _seal(key: bytes, purpose: str, first: str, second: str) -> str:
    payload = f"{first}.{second}"
    return f"{payload}.{_sign(key, purpose, payload)}"


def _open(key: bytes, purpose: str, cookie: str | None) -> tuple[str, str] | None:
    """The two fields of a cookie this process sealed, else None."""
    parts = (cookie or "").split(".")
    if len(parts) != 3 or not cookie or not cookie.isascii():
        return None
    first, second, signature = parts
    if not hmac.compare_digest(signature, _sign(key, purpose, f"{first}.{second}")):
        return None
    return first, second


def session_token(cfg: Config, user_id: str, now: float | None = None) -> str:
    expires = int(time.time() if now is None else now) + SESSION_MAX_AGE_SECONDS
    return _seal(cfg.session_key, _SESSION_PURPOSE, user_id, str(expires))


def has_session(cookie: str | None, now: float | None = None) -> bool:
    """Whether `cookie` is an unexpired staff session under the key in force now."""
    cfg = config()
    if cfg is None:
        return False
    fields = _open(cfg.session_key, _SESSION_PURPOSE, cookie)
    if fields is None:
        return False
    try:
        expires = int(fields[1])
    except ValueError:
        return False
    return expires > (time.time() if now is None else now)


def _challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def _not_found() -> Response:
    return JSONResponse({"error": "Discord sign-in is not configured."}, status_code=404)


async def login(_: Request) -> Response:
    """`GET /auth/discord/login` - send the browser to Discord with state and PKCE."""
    cfg = config()
    if cfg is None:
        return _not_found()
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    query = urlencode(
        {
            "client_id": cfg.client_id,
            "response_type": "code",
            "redirect_uri": redirect_uri(),
            "scope": _SCOPES,
            "state": state,
            "code_challenge": _challenge(verifier),
            "code_challenge_method": "S256",
        }
    )
    response = RedirectResponse(f"{_AUTHORIZE_URL}?{query}", status_code=303)
    # Lax, not Strict: Discord's redirect back is a cross-site navigation.
    response.set_cookie(
        STATE_COOKIE,
        _seal(cfg.session_key, _STATE_PURPOSE, state, verifier),
        max_age=STATE_MAX_AGE_SECONDS,
        path="/auth/discord",
        httponly=True,
        secure=True,
        samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"
    return response


def _back(outcome: str | None) -> RedirectResponse:
    response = RedirectResponse(f"/replay?signin={outcome}" if outcome else "/replay", 303)
    response.delete_cookie(STATE_COOKIE, path="/auth/discord", secure=True, httponly=True)
    response.headers["Cache-Control"] = "no-store"
    return response


async def _staff_user_id(cfg: Config, code: str, verifier: str) -> str | None:
    """The signed-in user's id when they hold the staff role, else None.

    Raises `httpx.HTTPError` or `ValueError` when Discord's answer can't be trusted.
    """
    async with httpx.AsyncClient(timeout=10.0, headers={"User-Agent": _USER_AGENT}) as client:
        exchange = await client.post(
            f"{_API}/oauth2/token",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri(),
                "code_verifier": verifier,
            },
            auth=(cfg.client_id, cfg.client_secret),
        )
        exchange.raise_for_status()
        access = exchange.json().get("access_token")
        if not isinstance(access, str) or not access:
            raise ValueError("Discord's token response has no access token")
        member = await client.get(
            f"{_API}/users/@me/guilds/{cfg.guild_id}/member",
            headers={"Authorization": f"Bearer {access}"},
        )
    if member.status_code == 404:  # not in the guild at all
        return None
    member.raise_for_status()
    body = member.json()
    roles = body.get("roles") if isinstance(body, dict) else None
    user = body.get("user") if isinstance(body, dict) else None
    user_id = user.get("id") if isinstance(user, dict) else None
    if not isinstance(roles, list) or not isinstance(user_id, str) or not user_id.isdigit():
        raise ValueError("Discord's member response is malformed")
    return user_id if cfg.staff_role_id in roles else None


async def callback(request: Request) -> Response:
    """`GET /auth/discord/callback` - finish the sign-in and return to /replay."""
    cfg = config()
    if cfg is None:
        return _not_found()
    sealed = _open(cfg.session_key, _STATE_PURPOSE, request.cookies.get(STATE_COOKIE))
    code = request.query_params.get("code", "")
    state = request.query_params.get("state", "")
    if sealed is None or not code or not hmac.compare_digest(sealed[0].encode(), state.encode()):
        return _back("failed")
    try:
        user_id = await _staff_user_id(cfg, code, sealed[1])
    except (httpx.HTTPError, ValueError) as error:
        # The class only: an httpx message carries the URL, and with it the guild id.
        log.warning("discord sign-in failed: %s", type(error).__name__)
        return _back("failed")
    if user_id is None:
        return _back("not_staff")
    response = _back(None)
    response.set_cookie(
        SESSION_COOKIE,
        session_token(cfg, user_id),
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        secure=True,
        samesite="strict",
    )
    return response

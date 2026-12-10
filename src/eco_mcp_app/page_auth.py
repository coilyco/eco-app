"""Page-password gate for the URL-only surfaces (/replay, /social).

The SPA prompts for a password before it shows /replay and /social, and posts the
answer to `POST /page-auth`. The /replay/api feed is behind the same password,
enforced on the server (COI-4434): the feed lists every player action by name.
A correct answer earns a cookie, and `http_app.ReplayGate` checks it. /social's
data is not gated here.

The cookie is an HMAC keyed by the password, so there is no session store and
changing the password revokes every unlock. `POST /page-auth` has no rate limit,
so the password must be a long random string.

Prefer the `ECO_PAGE_PASSWORD` env var. Fall back to SSM
`/coilyco/eco-app/page-password` in `us-east-1` via boto3, then the `aws` CLI,
mirroring the admin-key lookup in `species.py`. With nothing configured, mock
replay data stays open so a bare checkout works, and a real replay source is
refused.
"""

from __future__ import annotations

import hashlib
import hmac
import os

_ENV_VAR = "ECO_PAGE_PASSWORD"
_SSM_PARAM_NAME = "/coilyco/eco-app/page-password"
_SSM_REGION = "us-east-1"

UNLOCK_COOKIE = "eco_page_unlock"
UNLOCK_MAX_AGE_SECONDS = 30 * 24 * 60 * 60
# Names what the HMAC is for. Bump it to revoke every cookie without a new password.
_UNLOCK_PURPOSE = b"eco-app/page-unlock/v1"

# Cached for the life of the process — SSM round-trips are slow and the
# password doesn't rotate mid-request. `None` means "not looked up yet or
# nothing available"; the env var is re-read every call so tests and hot
# reload see changes without a restart.
_PASSWORD_CACHE: str | None = None
_LOOKED_UP = False


def get_page_password() -> str | None:
    """The configured page password, or None when none is set anywhere.

    Prefers `ECO_PAGE_PASSWORD`; falls back to a one-time SSM lookup.
    """
    env = os.environ.get(_ENV_VAR)
    if env:
        return env
    global _PASSWORD_CACHE, _LOOKED_UP
    if _LOOKED_UP:
        return _PASSWORD_CACHE
    _LOOKED_UP = True
    _PASSWORD_CACHE = _fetch_from_ssm()
    return _PASSWORD_CACHE


def password_required() -> bool:
    """True when a password is configured, so the gate should engage."""
    return bool(get_page_password())


def verify_password(candidate: str) -> bool:
    """Constant-time compare `candidate` against the configured password.

    False when no password is configured (nothing to match against) or on
    mismatch. `hmac.compare_digest` keeps the check timing-safe.
    """
    secret = get_page_password()
    if not secret:
        return False
    return _same(candidate, secret)


def unlock_token() -> str | None:
    """The cookie value that proves an unlock, or None when no password is set."""
    secret = get_page_password()
    if not secret:
        return None
    return hmac.new(_encode(secret), _UNLOCK_PURPOSE, hashlib.sha256).hexdigest()


def is_unlocked(cookie: str | None) -> bool:
    """Whether `cookie` was issued under the password in force now."""
    token = unlock_token()
    return bool(token and cookie) and _same(cookie or "", token or "")


def _encode(value: str) -> bytes:
    # A request can carry non-ASCII or a lone surrogate, which must not raise.
    return value.encode("utf-8", "surrogatepass")


def _same(left: str, right: str) -> bool:
    return hmac.compare_digest(_encode(left), _encode(right))


def _fetch_from_ssm() -> str | None:
    # boto3 path — only taken if boto3 is installed (it isn't in the slim prod
    # image; the env var path covers k3s). Mirrors species._fetch_admin_key.
    try:
        import boto3  # type: ignore[import-not-found]

        client = boto3.client("ssm", region_name=_SSM_REGION)
        resp = client.get_parameter(Name=_SSM_PARAM_NAME, WithDecryption=True)
        return str(resp["Parameter"]["Value"])
    except ImportError:
        pass
    except Exception:
        return None
    # AWS CLI fallback — zero runtime deps, uses whatever creds the caller has.
    # Primary path for local dev on this repo.
    import shutil
    import subprocess

    if not shutil.which("aws"):
        return None
    try:
        result = subprocess.run(
            [
                "aws",
                "ssm",
                "get-parameter",
                "--name",
                _SSM_PARAM_NAME,
                "--with-decryption",
                "--region",
                _SSM_REGION,
                "--query",
                "Parameter.Value",
                "--output",
                "text",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    value = result.stdout.strip()
    return value or None

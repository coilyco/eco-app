"""The Cloudflare Web Analytics beacon on the SPA shell (docs/frontend/web-analytics.md).

The token is never committed. The environment carries it, and unset renders nothing.
"""

from __future__ import annotations

import logging
import os
import re

ENV_VAR = "CF_WEB_ANALYTICS_TOKEN"
BEACON_SRC = "https://static.cloudflareinsights.com/beacon.min.js"
_TOKEN = re.compile(r"[0-9a-f]{32}")
_HEAD_END = re.compile(r"</head>", re.IGNORECASE)
_log = logging.getLogger(__name__)


def token_from_env() -> str | None:
    """The configured beacon token. A value of the wrong shape loads nothing."""
    token = os.environ.get(ENV_VAR, "").strip()
    if not token:
        return None
    if not _TOKEN.fullmatch(token):
        _log.warning("%s is not a 32-character hex token, so no page loads the beacon", ENV_VAR)
        return None
    return token


def apply(doc: str, token: str | None) -> str:
    """The shell with the deferred beacon before `</head>`, unchanged with no token."""
    if not token:
        return doc
    config = f'{{"token": "{token}"}}'
    tag = f"<script defer src=\"{BEACON_SRC}\" data-cf-beacon='{config}'></script>"
    return _HEAD_END.sub(lambda m: f"  {tag}\n  {m.group(0)}", doc, count=1)

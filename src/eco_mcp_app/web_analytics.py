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

# Leaves out a browser that asked (?no-analytics=1, =0 undoes it) or that reports
# navigator.webdriver. coilyco/website's loaders carry the same switch.
_LOADER = """<script data-beacon-page>
  ;(() => {
    const asked = new URLSearchParams(location.search).get("no-analytics")
    let left = asked === "1"
    try {
      if (asked === "1") localStorage.setItem("noAnalytics", "1")
      if (asked === "0") localStorage.removeItem("noAnalytics")
      left = localStorage.getItem("noAnalytics") === "1"
    } catch {}
    if (left || navigator.webdriver) return
    const tag = document.createElement("script")
    tag.src = "BEACON_SRC"
    tag.dataset.cfBeacon = '{"token": "TOKEN"}'
    document.head.append(tag)
  })()
</script>"""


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
    """The shell with the beacon's loader before `</head>`, unchanged with no token."""
    if not token:
        return doc
    tag = _LOADER.replace("BEACON_SRC", BEACON_SRC).replace("TOKEN", token)
    return _HEAD_END.sub(lambda m: f"  {tag}\n  {m.group(0)}", doc, count=1)

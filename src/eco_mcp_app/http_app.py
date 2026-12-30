"""ASGI wrapper that exposes the MCP server over Streamable-HTTP.

Used for the homelab deploy (eco-mcp.coilysiren.me). Claude Desktop still
talks to this process over stdio via `__main__.py`; HTTP is for hosts that
connect to an MCP server by URL.

Built on Starlette (not plain FastAPI) so `Mount("/mcp", ...)` cleanly
matches both `/mcp` and `/mcp/` without the trailing-slash redirect FastAPI
inserts by default. Middleware normalizes bare-path `/mcp` to the mount path
so both forms work.

Also exposes the `/preview*.json` data plane the React SPA consumes
(`/preview.json`, `/preview-map.json`, `/preview/<tool>.json`). Product UX
lives in the SPA (`frontend/`); MCP results are data-only.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from collections import OrderedDict
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager, suppress
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast
from urllib.parse import urlencode

import httpx
import mcp.types as mt
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from starlette.applications import Starlette
from starlette.datastructures import MutableHeaders
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.requests import HTTPConnection, Request
from starlette.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
)
from starlette.routing import BaseRoute, Mount, Route
from starlette.staticfiles import StaticFiles

from . import (
    discord_auth,
    law_card,
    law_catalog,
    link_preview_pages,
    norms,
    page_auth,
    replay_front,
    seo,
    shell_head,
    web_analytics,
)
from .balance import balance_payload
from .cost import CostParams
from .daily import daily_json, volume_dir
from .daily_keep import keep_forever
from .dual_routes import DualRouteRegistry
from .eco_info import fetch_eco_info_payload
from .food import fetch_food_report
from .item_prices import fetch_item_prices, typical_cycle_sales
from .items import fetch_item_index, fetch_item_pivot
from .labor_board import fetch_labor_board
from .labor_price import calorie_price
from .laws import LAW_STATES, fetch_law_text
from .link_preview import BOT_BUDGET_S, Preview, PreviewCache, budget_for
from .link_preview_card import render as render_card
from .livereload import DEBUG, livereload_route
from .map import build_map_payload, fetch_map_bundle
from .price_history import fetch_item_price_history
from .recipe_roi import all_stages, reference_prices, roi_payload
from .recipes import load_recipe_index
from .server import (
    ADMIN_API_KEY_ENV,
    _get_admin_token,
    _recipe_items,
    build_server,
)
from .tag_prices import fetch_tag_prices
from .telemetry import init_telemetry, instrument_asgi

if TYPE_CHECKING:
    from starlette.types import ASGIApp, Message, Receive, Scope, Send


class FrameAncestorsCSP:
    """ASGI middleware — allow coilysiren.me to iframe-embed this site.

    Lived on the jobs tracker app when /jobs was its own Jinja surface (the
    eco-modding page on the personal site embeds it); now that every page is
    the SPA, the header applies site-wide. Keep X-Frame-Options unset
    everywhere (app + ingress).
    """

    CSP = "frame-ancestors 'self' https://www.coilysiren.me https://coilysiren.me"

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_csp(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                # A route's own policy (a served SVG) keeps its rules and gains this one.
                own = headers.get("Content-Security-Policy")
                headers["Content-Security-Policy"] = f"{own}; {self.CSP}" if own else self.CSP
            await send(message)

        await self.app(scope, receive, send_with_csp)


def replay_unlocked(cookies: Mapping[str, str]) -> bool:
    """Whether a password cookie or a Discord staff session opens /replay (COI-4486)."""
    return page_auth.is_unlocked(cookies.get(page_auth.UNLOCK_COOKIE)) or discord_auth.has_session(
        cookies.get(discord_auth.SESSION_COOKIE)
    )


class ReplayGate:
    """ASGI middleware - the /replay/api mount behind the page password (COI-4434).

    Wraps the whole mount, so a route added later is gated too. `required` says
    whether a caller needs the cookie. With no password it is still true for a
    real replay source, so a missing secret refuses rather than publishes.
    """

    def __init__(self, app: ASGIApp, required: Callable[[], bool]) -> None:
        self.app = app
        self.required = required

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_uncached(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["Cache-Control"] = "no-store"
            await send(message)

        cookies = HTTPConnection(scope).cookies
        if self.required() and not replay_unlocked(cookies):
            refusal = JSONResponse(
                {
                    "error": {
                        "code": "page_password_required",
                        "message": "Enter the page password to read the chronicle.",
                    }
                },
                status_code=401,
            )
            await refusal(scope, receive, send_uncached)
            return
        await self.app(scope, receive, send_uncached)


class CoilycoDevCors:
    """ASGI middleware - lets the coilyco.dev dashboard call `/mcp` and `/preview/`.

    coilyco.dev/dash/eco is a static page that fetches from the viewer's
    browser (teable:coilyco/eco-app#8362). Exactly one origin, never `*`, and
    only the MCP mount plus the read-only `/preview*` data plane; `/page-auth`,
    `/admin` and the SPA stay same-origin. The preflight is answered here
    because every scoped route would 405 an OPTIONS. Headers mirror
    infrastructure's `caddy/sites-manual/tailnet-api.caddy`.
    """

    ORIGINS = ("https://coilyco.dev",)

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.cors = CORSMiddleware(
            app,
            allow_origins=self.ORIGINS,
            allow_methods=("GET", "POST", "DELETE", "OPTIONS"),
            allow_headers=(
                "Content-Type",
                "Accept",
                "Mcp-Session-Id",
                "Mcp-Protocol-Version",
                "Last-Event-Id",
            ),
            expose_headers=("Mcp-Session-Id",),
        )

    @staticmethod
    def _scoped(path: str) -> bool:
        if path in ("/mcp", "/preview.json", "/preview-map.json"):
            return True
        return path.startswith(("/mcp/", "/preview/"))

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not self._scoped(scope.get("path", "")):
            await self.app(scope, receive, send)
            return

        # CORSMiddleware adds Vary only when it grants the origin, so a cache
        # could otherwise replay an Origin-less response to the dashboard.
        async def send_with_vary(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                vary = {v.strip().lower() for v in headers.get("vary", "").split(",")}
                if "origin" not in vary:
                    headers.add_vary_header("Origin")
            await send(message)

        await self.cors(scope, receive, send_with_vary)


# Only /preview JSON bodies of this many bytes or more are gzipped. The ~1.2 MB
# recipes graph is the motivating case; tiny error payloads skip the CPU cost.
GZIP_MIN_SIZE = 1024


class PreviewGzip:
    """GZipMiddleware scoped to the `/preview*` JSON data plane (eco-app#8390).

    `recipes.json` and the other `/preview/<tool>.json` routes ship the whole
    recipe graph (~1.2 MB) and gzip to ~125 KB. Gzip is scoped to the one-shot
    JSON `/preview*` routes rather than applied app-wide: the `/mcp/`
    Streamable-HTTP transport answers with SSE whose events must reach the
    client incrementally rather than sit behind a compression decision, and the
    SPA shell plus its content-hashed assets (a subset binary) gain nothing
    from gzip at this layer.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.gzip = GZipMiddleware(app, minimum_size=GZIP_MIN_SIZE)

    @staticmethod
    def _scoped(path: str) -> bool:
        # Same set CoilycoDevCors routes: the read-only /preview* data plane.
        return path in ("/preview.json", "/preview-map.json") or path.startswith("/preview/")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and self._scoped(scope.get("path", "")):
            await self.gzip(scope, receive, send)
        else:
            await self.app(scope, receive, send)


class NormalizeMcpPath:
    """ASGI middleware — rewrites scope.path `/mcp` → `/mcp/` before routing.

    Starlette's `Mount("/mcp", ...)` matches `/mcp/` and `/mcp/anything` but
    not bare `/mcp`. Some MCP clients POST straight to `/mcp` and don't follow
    redirects. Normalizing here is less invasive than two overlapping routes.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope.get("path") == "/mcp":
            scope = {**scope, "path": "/mcp/", "raw_path": b"/mcp/"}
        await self.app(scope, receive, send)


def _is_truthy(value: str | None) -> bool:
    """True when a query-param string reads truthy (1/true/yes/on)."""
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


def _cost_params(params: Any) -> CostParams:
    """Read `?caloriePrice=` / `?minutePrice=` into a `CostParams`.

    An absent or non-numeric calorie price falls back to the labor_price rate,
    and minutes to 0.0, so a garbage query string never 500s the recipes page.
    """

    def _num(key: str, default: float = 0.0) -> float:
        raw = params.get(key)
        if raw is None or str(raw).strip() == "":
            return default
        try:
            return float(raw)
        except (TypeError, ValueError):
            return default

    return CostParams(
        calorie_cost=_num("caloriePrice", calorie_price()), minute_cost=_num("minutePrice")
    )


# Server-side script extensions. A request for one is never a client route on a Python service, it
# is a scanner looking for a PHP host.
# `.json` is here because every real JSON endpoint is a registered route above the catch-all.
_NEVER_SPA_SUFFIXES: tuple[str, ...] = (
    ".php",
    ".asp",
    ".aspx",
    ".jsp",
    ".cgi",
    ".env",
    ".json",
)

# The one dotted prefix that is a legitimate web path (ACME challenges,
# security.txt). Everything else starting with a dot is a dotfile probe.
_ALLOWED_DOT_PREFIX = ".well-known"


def _is_never_a_spa_route(path: str) -> bool:
    """True for paths the SPA router could never own.

    The catch-all answered `/.env`, `/.git/config` and `/.aws/credentials`
    with 200 and the SPA shell. Nothing sensitive was served — it is
    index.html, not the file — but "200 for /.env" and "404 for /.env" are
    very different postures to anyone reading the response, and it is why
    obvious 404-bait showed `num4XX: 0` in the traces (eco-app#215).

    Only shapes that cannot be a client route are rejected, so a real SPA
    route is never caught by accident.
    """
    lowered = path.lower().strip("/")
    if not lowered:
        return False
    segments = lowered.split("/")
    if any(seg.startswith(".") for seg in segments) and not lowered.startswith(_ALLOWED_DOT_PREFIX):
        return True
    return lowered.endswith(_NEVER_SPA_SUFFIXES)


# The shell names the hashed bundle, so a stale shell after a deploy points at assets that no
# longer exist. It revalidates every load against its ETag, the hashed assets never change.
SHELL_CACHE_CONTROL = "no-cache"
ASSET_CACHE_CONTROL = "public, max-age=31536000, immutable"


class HashedAssets(StaticFiles):
    """Vite's content-hashed `/assets`, cacheable forever."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            response.headers["Cache-Control"] = ASSET_CACHE_CONTROL
        return response


# The query words a link preview reads. Anything else (utm tags, paging) changes nothing.
PREVIEW_PARAMS = (
    *("id", "item", "name", "store", "q", "show"),
    *("skill", "station", "ingredient", "day"),
)
CARDS_KEPT = 128
CARD_CACHE_CONTROL = "public, max-age=300"


def _aimed(head: seo.Head, route: str, preview: Preview) -> seo.Head:
    """The route's head, saying this URL's facts."""
    site = seo.public_site()
    query = f"?{urlencode(preview.query)}" if preview.query else ""
    card = urlencode([("page", route), *preview.query, ("v", preview.digest())])
    return replace(
        head,
        url=f"{site}{route}{query}",
        og_title=preview.title,
        og_description=preview.description,
        image=f"{site}/og/fact.png?{card}",
        image_alt=f"{preview.subject}: {preview.headline}, {preview.label}",
    )


def create_app(route_registry: DualRouteRegistry | None = None) -> Starlette:
    init_telemetry()
    dual_routes = route_registry if route_registry is not None else DualRouteRegistry()
    mcp_server = build_server(dual_routes)
    session_manager = StreamableHTTPSessionManager(app=mcp_server, stateless=True)

    @asynccontextmanager
    async def lifespan(_: Starlette) -> AsyncIterator[None]:
        async with session_manager.run():
            volume = volume_dir()
            keeper = asyncio.create_task(keep_forever(volume)) if volume else None
            try:
                yield
            finally:
                if keeper:
                    keeper.cancel()
                    with suppress(asyncio.CancelledError):
                        await keeper

    call_tool_handler = mcp_server.request_handlers[mt.CallToolRequest]
    list_tools_handler = mcp_server.request_handlers[mt.ListToolsRequest]

    async def _list_tools() -> mt.ListToolsResult:
        result = await list_tools_handler(mt.ListToolsRequest(method="tools/list"))
        return cast(mt.ListToolsResult, result.root)

    # The built React SPA (frontend/dist, baked into the Docker image) owns the root and every
    # client route. A checkout without a frontend build serves the JSON/MCP APIs only and points
    # the visitor at the build verb.
    # Path is cwd-relative because the image WORKDIR and local `just http`
    # both run from the repo root; FRONTEND_DIST overrides for anything else.
    frontend_dist = Path(os.getenv("FRONTEND_DIST", "frontend/dist"))
    frontend_index = frontend_dist / "index.html"

    no_build_msg = (
        "Frontend not built. Run `just frontend-build` (or `just "
        "frontend-dev` for hot reload). JSON APIs are live at /preview.json, "
        "/preview/<tool>.json, /api/service, and /jobs/api/v1/*."
    )

    shell_cache: dict[str, tuple[tuple[int, int], str]] = {}
    beacon_token = web_analytics.token_from_env()

    def _shell_source() -> str:
        """The built shell, re-read only when the file changes on disk."""
        stat = frontend_index.stat()
        stamp = (stat.st_mtime_ns, stat.st_size)
        cached = shell_cache.get("index")
        if cached is None or cached[0] != stamp:
            cached = (stamp, frontend_index.read_text(encoding="utf-8"))
            shell_cache["index"] = cached
        return cached[1]

    previews = PreviewCache()
    cards: OrderedDict[tuple[str, str], bytes] = OrderedDict()

    async def _payload(url: str) -> Any:
        """A `/preview*` or `/jobs/api` read exactly as the page makes it, in process."""
        transport = httpx.ASGITransport(app=inner)
        async with httpx.AsyncClient(transport=transport, base_url="http://preview") as client:
            reply = await client.get(url, follow_redirects=True)
        return reply.json() if reply.status_code == 200 else None

    async def _preview(path: str, params: Any, budget: float) -> tuple[str, Preview] | None:
        route = seo.route_path(path)
        if route is None or route in link_preview_pages.STATIC:
            return None
        asked = {k: params[k] for k in PREVIEW_PARAMS if params.get(k)}
        found = await previews.get(
            f"{route}?{urlencode(asked)}",
            lambda: link_preview_pages.build(_payload, route, asked),
            budget,
        )
        return (route, found) if found else None

    async def _shell(request: Request, path: str) -> Response:
        """The SPA shell for this URL: its crawl posture in headers, its words in `<head>`.

        The `<body>` is identical for every route, so a crawler reading it cannot
        tell `/trade` from `/item?name=Iron Ore`, which is exactly how one page
        became an unbounded set of duplicates. The headers are what distinguish
        them, and a header works where a `<meta>` tag would need the crawler to
        run the bundle first. Link previews are the opposite case: a scraper
        reads `<head>` and runs no script, so the head carries per-route words.
        """
        query = request.url.query
        document = _shell_source()
        head = seo.head_for(path)
        if head is not None:
            budget = budget_for(request.headers.get("user-agent", ""))
            told = await _preview(path, request.query_params, budget)
            if told is not None:
                head = _aimed(head, *told)
            document = shell_head.apply(document, head)
        document = web_analytics.apply(document, beacon_token)
        etag = f'"{hashlib.sha256(document.encode()).hexdigest()[:32]}"'
        headers = {"Cache-Control": SHELL_CACHE_CONTROL, "ETag": etag}
        verdict = seo.classify(path, query)
        if verdict.canonical:
            headers["Link"] = f'<{verdict.canonical}>; rel="canonical"'
        else:
            headers["X-Robots-Tag"] = seo.NOINDEX_HEADER
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers=headers)
        return HTMLResponse(document, headers=headers)

    async def root(request: Request) -> Response:
        if frontend_index.is_file():
            return await _shell(request, "/")
        return PlainTextResponse(no_build_msg, status_code=404)

    async def preview_card(request: Request) -> Response:
        """`/og/fact.png?page=/tag&id=Wood` - that URL's facts as a picture. The words
        come from the facts alone, never from the query, and no facts means the
        route's own static card."""
        page = request.query_params.get("page", "")
        head = seo.head_for(page)
        if head is None:
            return PlainTextResponse("Not found", status_code=404)
        told = await _preview(page, request.query_params, BOT_BUDGET_S)
        if told is None:
            return RedirectResponse(head.image or f"{head.site}/og/default.png", status_code=302)
        route, preview = told
        query = f"?{urlencode(preview.query)}" if preview.query else ""
        address = seo.public_site().split("://", 1)[-1] + route + query
        key = (preview.digest(), f"{address} {preview.read_at}")
        png = cards.get(key)
        if png is None:
            png = await asyncio.to_thread(render_card, preview, address, frontend_dist / "og")
            cards[key] = png
            while len(cards) > CARDS_KEPT:
                cards.popitem(last=False)
        return Response(png, media_type="image/png", headers={"Cache-Control": CARD_CACHE_CONTROL})

    law_pngs: OrderedDict[tuple[str, int], bytes] = OrderedDict()

    async def law_png(request: Request) -> Response:
        """`/og/law.png?key=<variant>`: a law drawn like the in-game law window, from the
        Law export the deployment mounts at ECO_LAW_CIVICS_DIR. docs/law-card.md."""
        key = request.query_params.get("key", "")
        found = law_card.load_law(os.getenv(law_card.LAW_DIR_ENV), key)
        if found is None:
            return PlainTextResponse("Not found", status_code=404)
        doc, description, stamp = found
        png = law_pngs.get((key, stamp))
        if png is None:
            png = await asyncio.to_thread(
                law_card.render_law, doc, frontend_dist / "og", description
            )
            law_pngs[(key, stamp)] = png
            while len(law_pngs) > CARDS_KEPT:
                law_pngs.popitem(last=False)
        return Response(png, media_type="image/png", headers={"Cache-Control": CARD_CACHE_CONTROL})

    async def robots_txt(_: Request) -> Response:
        """`/robots.txt` — served by the app, not left to the catch-all.

        This path used to answer 200 with the SPA shell, so the crawler asked
        for rules and got HTML. No rules meant no limits.
        """
        return PlainTextResponse(seo.robots_txt(), media_type="text/plain")

    async def sitemap_xml(_: Request) -> Response:
        return Response(seo.sitemap_xml(), media_type="application/xml")

    async def spa_fallback(request: Request) -> Response:
        """Catch-all so the SPA's client-side routes survive a hard refresh.

        Registered last: every API route and mount above wins first. Real
        files in dist (favicon, the hashed assets) serve as themselves.
        Everything else is decided against `data/spa_routes.json`:

        * a retired path 301s to its replacement, so the crawler collapses the
          duplicate rather than seeing two live pages with one body
        * a path the router owns gets the shell, with its crawl posture
        * a path nothing owns gets a **404**

        That last one is the change that matters. The catch-all used to answer
        200 for every string anyone typed, which is a soft 404 to a crawler and
        an unbounded supply of them to an indexer.
        """
        path = request.path_params["path"]
        candidate = (frontend_dist / path).resolve()
        if candidate.is_file() and candidate.is_relative_to(frontend_dist.resolve()):
            served = FileResponse(candidate)
            if candidate.suffix == ".html":
                served.headers["Cache-Control"] = SHELL_CACHE_CONTROL
            return served
        if _is_never_a_spa_route(path):
            return PlainTextResponse("Not found", status_code=404)
        target = seo.redirect_target(path)
        if target is not None:
            query = request.url.query
            return RedirectResponse(f"{target}?{query}" if query else target, status_code=301)
        verdict = seo.classify(path, request.url.query)
        if not verdict.known:
            return PlainTextResponse("Not found", status_code=404)
        if not frontend_index.is_file():
            return PlainTextResponse(no_build_msg, status_code=404)
        return await _shell(request, path)

    async def service_info(_: Request) -> JSONResponse:
        # Service-discovery blob under `/api/service`, so `/info` is freed for the SPA React Info
        # page and falls through to the catch-all.
        tools_result = await _list_tools()
        names = sorted(t.name for t in tools_result.tools)
        return JSONResponse(
            {
                "service": "eco-app",
                "self": "/api/service",
                "mcp": "/mcp/",
                "jobs": "/jobs",
                "jobsApi": "/jobs/api/v1",
                "replay": "/replay",
                "replayApi": "/replay/api/v1",
                "health": "/healthz",
                "previewJson": "/preview.json",
                "previewMapJson": "/preview-map.json",
                "previewToolsJson": [f"/preview/{name}.json" for name in names],
            }
        )

    async def healthz(_: Request) -> JSONResponse:
        return JSONResponse({"ok": True})

    def page_password_needed() -> bool:
        # A real replay source with no password stays closed (COI-4434).
        return page_auth.password_required() or not replay_using_mock()

    async def page_auth_status(request: Request) -> JSONResponse:
        """`GET /page-auth` — does the SPA need to prompt for a password?

        The SPA gates /replay on this: `required=false` (no password
        and mock replay data, e.g. a bare local checkout) renders straight
        through. `discord` is there only when the Discord sign-in is configured.
        `unlocked` is true when nothing is required or this request
        carries either valid cookie.
        """
        required = page_password_needed()
        status = {
            "required": required,
            "unlocked": not required or replay_unlocked(request.cookies),
        }
        if discord_auth.enabled():
            status["discord"] = True
        return JSONResponse(
            status,
            headers={"Cache-Control": "no-store"},
        )

    async def page_auth_verify(request: Request) -> JSONResponse:
        """`POST {"password": ...}` — verify the page password (eco-app#73).

        Timing-safe compare against the configured password; the password
        itself never leaves the service. `ok=false` on mismatch or when no
        password is set. Success sets the cookie /replay/api requires.
        """
        try:
            body = await request.json()
        except (ValueError, TypeError):
            body = {}
        candidate = body.get("password", "") if isinstance(body, dict) else ""
        ok = page_auth.verify_password(str(candidate))
        response = JSONResponse({"ok": ok}, headers={"Cache-Control": "no-store"})
        token = page_auth.unlock_token()
        if ok and token:
            response.set_cookie(
                page_auth.UNLOCK_COOKIE,
                token,
                max_age=page_auth.UNLOCK_MAX_AGE_SECONDS,
                httponly=True,
                secure=True,
                samesite="strict",
            )
        return response

    # The `/preview*.json` family is the SPA data plane. The Jinja cards live only on MCP
    # `_meta.ui` for in-chat hosts.
    async def preview_map_json(request: Request) -> JSONResponse:
        server_arg = request.query_params.get("server")
        try:
            bundle = await fetch_map_bundle(server_arg)
        except httpx.HTTPError as e:
            return JSONResponse({"error": str(e)}, status_code=502)
        return JSONResponse(build_map_payload(bundle))

    def _resolve_admin_key() -> str | None:
        # Same precedence the MCP tool handlers use (env override, then SSM).
        return os.environ.get(ADMIN_API_KEY_ENV) or _get_admin_token()

    async def preview_tag_prices_json(request: Request) -> JSONResponse:
        """`/preview/tag-prices.json?tag=<tag>` — every member priced in one read."""
        tag = request.query_params.get("tag", "").strip()
        if not tag:
            return JSONResponse({"error": "tag query param is required"}, status_code=400)
        server_arg = request.query_params.get("server")
        payload = await fetch_tag_prices(tag, base_url=server_arg, api_key=_resolve_admin_key())
        if payload is None:
            return JSONResponse({"error": f"no tag is called {tag!r}"}, status_code=404)
        return JSONResponse(await _with_norms("/preview/tag-prices.json", payload, server_arg))

    async def preview_recipe_roi_json(request: Request) -> JSONResponse:
        """`/preview/recipe-roi.json` - each recipe's ROI at typical market prices (COI-4773).

        `product` or `recipe` narrows it, `verdict=negative` is the flagged list,
        and `caloriePrice` / `minutePrice` add a net-of-labor figure.
        """
        q = request.query_params
        labor = _cost_params(q)
        verdict = q.get("verdict", "").strip() or None
        if verdict not in (None, "positive", "neutral", "negative", "unknown", "skill", "research"):
            return JSONResponse({"error": f"unknown verdict {verdict!r}"}, status_code=400)
        # ROI feeds the balance pass, which reads one all-stages average (COI-6391).
        ctx = all_stages(await norms.live_context(q.get("server")))
        table = norms.load()
        payload = roi_payload(
            load_recipe_index(),
            reference_prices(table, ctx),
            product=q.get("product", "").strip() or None,
            recipe=q.get("recipe", "").strip() or None,
            verdict=verdict,
            calorie_price=labor.calorie_cost if q.get("caloriePrice") else None,
            minute_price=labor.minute_cost,
        )
        payload["normContext"] = table.context(ctx) if table else None
        return JSONResponse(payload)

    async def preview_balance_json(request: Request) -> JSONResponse:
        """`/preview/balance.json` - server settings and recipes against the base game."""
        return JSONResponse(balance_payload())

    async def preview_labor_board_json(request: Request) -> JSONResponse:
        """`/preview/labor-board.json` - open work orders and each town's missing specialties."""
        server_arg = request.query_params.get("server")
        payload = await fetch_labor_board(base_url=server_arg, api_key=_resolve_admin_key())
        return JSONResponse(payload)

    async def preview_items_json(request: Request) -> JSONResponse:
        """`/preview/items.json` — the SPA's `/items` list-page data plane.

        The union of every item ever bought / sold / crafted, built over the
        trades ledger + crafting atlas. A dedicated route (not the generic
        `/preview/<tool>.json`) so `?server=` passes straight through and the
        admin key is resolved server-side (eco-app#81).
        """
        server_arg = request.query_params.get("server")
        try:
            index = await fetch_item_index(base_url=server_arg, api_key=_resolve_admin_key())
        except httpx.HTTPError as e:
            return JSONResponse({"error": str(e)}, status_code=502)
        payload = index.to_dict()
        norms.add_past_items(payload, _recipe_items())
        return JSONResponse(await _with_norms("/preview/items.json", payload, server_arg))

    async def preview_law_json(request: Request) -> JSONResponse:
        """`/preview/law.json?name=<law>&state=Removed` - a law's plain text (COI-5150)."""
        name = request.query_params.get("name", "").strip()
        state = request.query_params.get("state", "").strip() or None
        if not name:
            return JSONResponse({"error": "name is required"}, status_code=400)
        if state is not None and state not in LAW_STATES:
            known = sorted(LAW_STATES)
            return JSONResponse({"error": f"state must be one of {known}"}, status_code=400)
        try:
            payload = await fetch_law_text(name, state, request.query_params.get("server"))
        except httpx.HTTPError as e:
            return JSONResponse({"error": str(e)}, status_code=502)
        return JSONResponse(payload)

    async def preview_laws_json(_: Request) -> JSONResponse:
        """`/preview/laws.json` - every catalog law as text, for the /laws page (COI-5676)."""
        laws = law_catalog.load_laws()
        if laws is None:
            return JSONResponse({"error": "no law catalog is mounted"}, status_code=404)
        return JSONResponse({"laws": laws})

    async def law_svg(request: Request) -> Response:
        """`/laws/<key>.svg` - the card eco-ops render_law.py drew for a catalog law."""
        path = law_catalog.card_path(request.path_params["key"])
        if path is None:
            return PlainTextResponse("Not found", status_code=404)
        # Served as a document when opened directly, so nothing in it may run.
        headers = {
            "Cache-Control": CARD_CACHE_CONTROL,
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
        }
        return Response(path.read_bytes(), media_type="image/svg+xml", headers=headers)

    law_card_pngs: OrderedDict[tuple[str, int], bytes] = OrderedDict()

    async def law_card_png(request: Request) -> Response:
        """`/laws/<key>.png` - the same card as `/laws/<key>.svg`, for Discord (COI-5709)."""
        key = request.path_params["key"]
        path = law_catalog.card_path(key)
        if path is None:
            return PlainTextResponse("Not found", status_code=404)
        stamp = path.stat().st_mtime_ns
        png = law_card_pngs.get((key, stamp))
        if png is None:
            png = await asyncio.to_thread(law_catalog.card_png, path)
            if png is None:
                return PlainTextResponse("No rasterizer in this image", status_code=503)
            law_card_pngs[(key, stamp)] = png
            while len(law_card_pngs) > CARDS_KEPT:
                law_card_pngs.popitem(last=False)
        return Response(png, media_type="image/png", headers={"Cache-Control": CARD_CACHE_CONTROL})

    async def preview_food_json(request: Request) -> JSONResponse:
        """`/preview/food.json` - confirmed-food restock and overstock signals."""
        server_arg = request.query_params.get("server")
        try:
            report = await fetch_food_report(base_url=server_arg, api_key=_resolve_admin_key())
        except httpx.HTTPError as e:
            return JSONResponse({"error": str(e)}, status_code=502)
        return JSONResponse(report.to_dict())

    async def preview_eco_info_json(request: Request) -> JSONResponse:
        """`/preview/eco-info.json` - DiscordLink's Server Status facts, for Echo's widget."""
        try:
            payload = await fetch_eco_info_payload(request.query_params.get("server"))
        except httpx.HTTPError as e:
            return JSONResponse({"error": str(e)}, status_code=502)
        return JSONResponse(payload)

    async def preview_item_json(request: Request) -> JSONResponse:
        """`/preview/item.json?item=<id>` — the SPA's per-item pivot data plane.

        Every trade + crafting event that pivots on one item id, newest first
        (eco-app#81). `?server=` passes through; the admin key is resolved
        server-side.
        """
        item = request.query_params.get("item", "").strip()
        if not item:
            return JSONResponse({"error": "item query param is required"}, status_code=400)
        server_arg = request.query_params.get("server")
        try:
            pivot = await fetch_item_pivot(item, base_url=server_arg, api_key=_resolve_admin_key())
        except httpx.HTTPError as e:
            return JSONResponse({"error": str(e)}, status_code=502)
        payload = pivot.to_dict()
        ctx = await norms.live_context(server_arg)
        payload["typicalCycleSales"] = typical_cycle_sales(item, ctx.cycle)
        return JSONResponse(await _with_norms("/preview/item.json", payload, server_arg))

    async def preview_item_prices_json(request: Request) -> JSONResponse:
        """`/preview/item-prices.json?item=<id>` - every sale price of one item (COI-5743).

        Numbers only: no sampling, deduping or cap, and no player, store or currency
        names. The item page loads it lazily, apart from `/preview/item.json`.
        """
        item = request.query_params.get("item", "").strip()
        if not item:
            return JSONResponse({"error": "item query param is required"}, status_code=400)
        server_arg = request.query_params.get("server")
        try:
            ctx = await norms.live_context(server_arg)
            payload = await fetch_item_prices(
                item, ctx.cycle, base_url=server_arg, api_key=_resolve_admin_key()
            )
        except httpx.HTTPError as e:
            return JSONResponse({"error": str(e)}, status_code=502)
        return JSONResponse(payload)

    async def preview_price_history_json(request: Request) -> JSONResponse:
        """Current-cycle unit-price distribution and specialty unlock markers.

        `item` and `currency` are both required so two currency markets are
        never blended. The source fetches degrade inside the contract rather
        than turning missing progression or recipes into a misleading 500.
        """
        item = request.query_params.get("item", "").strip()
        currency = request.query_params.get("currency", "").strip()
        if not item or not currency:
            return JSONResponse(
                {"error": "item and currency query params are required"}, status_code=400
            )
        payload = await fetch_item_price_history(
            item,
            currency,
            base_url=request.query_params.get("server"),
            api_key=_resolve_admin_key(),
        )
        server_arg = request.query_params.get("server")
        return JSONResponse(await _with_norms("/preview/price-history.json", payload, server_arg))

    async def _with_norms(route: str, payload: Any, server_arg: str | None) -> Any:
        norms.annotate(route, payload, await norms.live_context(server_arg))
        return payload

    def _extract_json_block(call_result: mt.CallToolResult) -> Any:
        for block in call_result.content:
            text = getattr(block, "text", "") or ""
            try:
                return json.loads(text)
            except (ValueError, TypeError):
                continue
        return None

    async def preview_tool(request: Request) -> Response:
        """Dispatch any MCP tool by name and return its JSON content block.

        The SPA consumes `/preview/<tool>.json?<args>` — query-string args pass
        straight through as the tool's `arguments`, so
        `/preview/get_species.json?name=Bison` works. The `.json` suffix is
        required; the product UI is the SPA.
        """
        raw_name = request.path_params["tool"]
        if not raw_name.endswith(".json"):
            return JSONResponse(
                {"error": "only the .json data endpoint is served (e.g. /preview/<tool>.json)"},
                status_code=404,
            )
        tool_name = raw_name[: -len(".json")]
        # A dual-route tool served elsewhere (`get_stores` at `/preview/stores.json`)
        # goes to its typed route, which coerces `?limit=0`. Here every query value
        # stays a string and fails the tool schema.
        canonical = dual_routes.rest_path(tool_name)
        if canonical is not None and canonical != request.url.path:
            query = request.url.query
            return RedirectResponse(f"{canonical}?{query}" if query else canonical, 307)
        args = dict(request.query_params)
        req = mt.CallToolRequest(
            method="tools/call",
            params=mt.CallToolRequestParams(name=tool_name, arguments=args),
        )
        try:
            result = await call_tool_handler(req)
        except Exception as e:
            return JSONResponse({"error": str(e)}, status_code=500)
        call_result = cast(mt.CallToolResult, result.root)
        payload = _extract_json_block(call_result)
        if payload is None and call_result.isError:
            text = " ".join(getattr(block, "text", "") or "" for block in call_result.content)
            return JSONResponse({"error": text.strip() or "tool error"}, status_code=400)
        if payload is None:
            return JSONResponse(
                {"error": f"tool '{tool_name}' did not return a JSON content block"},
                status_code=404,
            )
        return JSONResponse(payload)

    async def handle_mcp(scope: Scope, receive: Receive, send: Send) -> None:
        await session_manager.handle_request(scope, receive, send)

    # The jobs JSON API (eco_spec_tracker) and the replay JSON API (eco_replay,
    # the Chronicler mirror) are self-contained FastAPI apps mounted under
    # /jobs/api and /replay/api. Their browser UIs are the SPA's /jobs and
    # /replay routes, served by the catch-all below. Imported here (not module
    # top) so the mounts only exist on the ASGI path, keeping stdio lean.
    from eco_replay.main import app as replay_app
    from eco_replay.main import using_mock as replay_using_mock
    from eco_spec_tracker.main import app as jobs_app

    routes: list[BaseRoute] = [
        Route("/", root, methods=["GET"]),
        # Service-discovery JSON lives at `/api/service` so `/info` falls through to the SPA.
        # `/healthz` and `/page-auth` stay on their bare paths: the k8s probe and the
        # SPA page-auth gate hardcode them.
        Route("/api/service", service_info, methods=["GET"]),
        # Explicit routes so crawl files cannot fall through to the catch-all SPA shell.
        Route("/robots.txt", robots_txt, methods=["GET"]),
        Route("/sitemap.xml", sitemap_xml, methods=["GET"]),
        Route("/healthz", healthz, methods=["GET"]),
        Route("/og/fact.png", preview_card, methods=["GET"]),
        Route("/og/law.png", law_png, methods=["GET"]),
        Route("/laws/{key}.svg", law_svg, methods=["GET"]),
        Route("/laws/{key}.png", law_card_png, methods=["GET"]),
        Route("/page-auth", page_auth_status, methods=["GET"]),
        Route("/page-auth", page_auth_verify, methods=["POST"]),
        Route("/auth/discord/login", discord_auth.login, methods=["GET"]),
        Route(discord_auth.CALLBACK_PATH, discord_auth.callback, methods=["GET"]),
        Route("/preview/replay-front.json", replay_front.route, methods=["GET"]),
        *dual_routes.starlette_routes(),
        Route("/preview-map.json", preview_map_json, methods=["GET"]),
        Route("/preview/items.json", preview_items_json, methods=["GET"]),
        Route("/preview/food.json", preview_food_json, methods=["GET"]),
        Route("/preview/law.json", preview_law_json, methods=["GET"]),
        Route("/preview/laws.json", preview_laws_json, methods=["GET"]),
        Route("/preview/daily.json", daily_json, methods=["GET"]),
        Route("/preview/eco-info.json", preview_eco_info_json, methods=["GET"]),
        Route("/preview/item.json", preview_item_json, methods=["GET"]),
        Route("/preview/item-prices.json", preview_item_prices_json, methods=["GET"]),
        Route("/preview/price-history.json", preview_price_history_json, methods=["GET"]),
        Route("/preview/tag-prices.json", preview_tag_prices_json, methods=["GET"]),
        Route("/preview/recipe-roi.json", preview_recipe_roi_json, methods=["GET"]),
        Route("/preview/balance.json", preview_balance_json, methods=["GET"]),
        Route("/preview/labor-board.json", preview_labor_board_json, methods=["GET"]),
        Route("/preview/{tool}", preview_tool, methods=["GET"]),
        Mount("/mcp", app=handle_mcp),
        Mount("/jobs/api", app=jobs_app),
        Mount("/replay/api", app=ReplayGate(replay_app, page_password_needed)),
    ]
    if (frontend_dist / "assets").is_dir():
        routes.append(Mount("/assets", app=HashedAssets(directory=frontend_dist / "assets")))
    if DEBUG:
        routes.append(livereload_route)
    routes.append(Route("/{path:path}", spa_fallback, methods=["GET"]))
    inner = Starlette(lifespan=lifespan, routes=routes)
    inner.add_middleware(NormalizeMcpPath)
    inner.add_middleware(FrameAncestorsCSP)
    inner.add_middleware(CoilycoDevCors)
    inner.add_middleware(PreviewGzip)
    return instrument_asgi(inner)


app = create_app()

FROM node:22-bookworm-slim AS frontend

WORKDIR /frontend

RUN corepack enable

COPY frontend/package.json frontend/pnpm-lock.yaml /frontend/
# A cold install takes 3-6 s, but it has hung 15-16 min on the final tarball
# three times (COI-2066), which holds the deploy runner. pnpm's own fetchTimeout
# did not cut those stalls, so a wall-clock bound plus retry does. Only a bound
# hit (exit 124) retries - a real install failure still fails at once.
ARG PNPM_INSTALL_TIMEOUT_SECONDS=90
RUN for attempt in 1 2 3; do \
      timeout "${PNPM_INSTALL_TIMEOUT_SECONDS}" pnpm install --frozen-lockfile && exit 0; \
      status=$?; \
      [ "${status}" -eq 124 ] || exit "${status}"; \
      echo "pnpm install passed ${PNPM_INSTALL_TIMEOUT_SECONDS}s (attempt ${attempt} of 3)" >&2; \
    done; \
    exit 1

COPY frontend/ /frontend/
# The SPA route table is shared with the Python service (robots.txt, sitemap,
# crawl rules), so it lives in data/ rather than under frontend/. This lands it
# where frontend/src/routes.tsx's `../../data/` import resolves. The homepage's
# server brief lives beside it for the same reason (frontend/src/lib/serverBrief.ts).
COPY data/spa_routes.json /data/spa_routes.json
COPY data/server_brief.json /data/server_brief.json
# The browser DSN is public by design, but it stays out of tracked files.
ARG VITE_SENTRY_DSN=""
RUN VITE_SENTRY_DSN="$VITE_SENTRY_DSN" pnpm build

# The compiler stamps its version into every DLL, so a floating tag moves release bytes.
# Bump the version and digest on purpose, with the Eco reference pin (COI-5389).
FROM mcr.microsoft.com/dotnet/sdk:10.0.405@sha256:75e4e163eab3277548a21815b44d3ac4aef3ecfd86150ab7543ba9074555dc2e AS mods

RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 \
    && rm -rf /var/lib/apt/lists/*

ARG MOD_SOURCE_REVISION=dev

WORKDIR /src

COPY mods/ /src/mods/
COPY scripts/mods-gate.sh scripts/mod_packages.py /src/scripts/

RUN sh scripts/mods-gate.sh build-mods
RUN python3 scripts/mod_packages.py package \
    --repo-root /src \
    --output /mod-packages \
    --revision "${MOD_SOURCE_REVISION}"

FROM python:3.13-slim-bookworm AS runtime

# /laws/<key>.png rasterizes the mounted law cards, which ask for Lato first (COI-5709).
RUN apt-get update \
    && apt-get install -y --no-install-recommends librsvg2-bin fonts-lato fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.12.0 /uv /uvx /bin/

WORKDIR /app

COPY pyproject.toml uv.lock /app/
RUN uv sync --frozen --no-dev --no-install-project

COPY . /app
RUN uv sync --frozen --no-dev

COPY --from=frontend /frontend/dist /app/frontend/dist
COPY --from=mods /mod-packages /mod-packages

ENV PORT=4000
EXPOSE $PORT

CMD ["sh", "-c", ".venv/bin/uvicorn eco_mcp_app.http_app:app --host 0.0.0.0 --port $PORT"]

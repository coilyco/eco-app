#!/usr/bin/env bash
# Builds the Dockerfile frontend stage from the repo-root context, without publishing.
# This is the PR gate for a Dockerfile context miss (a frontend `data/` import with
# no matching COPY), which the pull_request event would otherwise skip until main builds.
set -euo pipefail

cd "$(dirname "$0")/.."

docker build \
  --target frontend \
  --build-arg VITE_SENTRY_DSN="" \
  -t eco-app:pr-frontend-check \
  .

echo "frontend stage build succeeded"

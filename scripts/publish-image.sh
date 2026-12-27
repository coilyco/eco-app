#!/usr/bin/env bash
set -euo pipefail

registry="ghcr.io"
image_name="coilyco/eco-app"

if [ -z "${GITHUB_TOKEN:-}" ]; then
  echo "GITHUB_TOKEN is required for the trusted image-publish lane." >&2
  exit 1
fi

sha="${GITHUB_SHA:-$(git rev-parse HEAD)}"
case "${sha}" in
  *[!0-9a-f]*|"")
    echo "eco-app source sha is not a lowercase hexadecimal commit id." >&2
    exit 1
    ;;
esac
if [ "${#sha}" -ne 40 ]; then
  echo "eco-app source sha must be a full 40-character commit id." >&2
  exit 1
fi

image="${registry}/${image_name}:${sha}"
docker_config="$(mktemp -d)"
trap 'rm -rf "${docker_config}"' EXIT
chmod 700 "${docker_config}"
export DOCKER_CONFIG="${docker_config}"

printf '%s' "${GITHUB_TOKEN}" \
  | docker login "${registry}" --username "${GITHUB_ACTOR:-coilyco-ops}" --password-stdin

# A tag names one image (COI-1828): a rebuild at this sha would republish it at a new
# digest. Only an absent tag is built, and any other registry answer stops the run.
if existing="$(docker manifest inspect "${image}" 2>&1)"; then
  digest="$(docker buildx imagetools inspect "${image}" --format '{{.Manifest.Digest}}')"
  echo "==> ${image} is already published at ${digest}, so nothing was built." >&2
  exit 0
elif ! printf '%s' "${existing}" | grep -qiE 'no such manifest|manifest unknown'; then
  echo "could not tell whether ${image} exists: ${existing}" >&2
  exit 1
fi

echo "==> building ${image}"
docker build \
  --pull \
  --label "org.opencontainers.image.source=https://github.com/coilyco/eco-app" \
  --build-arg VITE_SENTRY_DSN="${SENTRY_DSN:-}" \
  --build-arg MOD_SOURCE_REVISION="${sha}" \
  -t "${image}" \
  .

echo "==> publishing ${image}"
docker push "${image}"

docker manifest inspect "${image}" >/dev/null
echo "verified immutable manifest ${image}"

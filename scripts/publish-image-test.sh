#!/usr/bin/env bash
# Drives publish-image.sh against a stub docker, so the existing-tag rule is checked
# without a daemon or a registry (COI-1828).
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
work="$(mktemp -d)"
trap 'rm -rf "${work}"' EXIT
mkdir "${work}/bin"

# MANIFEST says how the tag lookup answers: absent, present or error.
cat >"${work}/bin/docker" <<'STUB'
#!/usr/bin/env bash
case "$1" in
  build) echo build >>"${STUB_DIR}/builds" ;;
  push) echo push >>"${STUB_DIR}/pushes" ;;
  login) cat >/dev/null ;;
  buildx) echo "sha256:feedface" ;;
  manifest)
    case "${MANIFEST}" in
      present) ;;
      absent)
        [ -f "${STUB_DIR}/pushes" ] && exit 0
        echo "no such manifest: ghcr.io/coilyco/eco-app:tag" >&2
        exit 1
        ;;
      error) echo "Get ghcr.io: unauthorized" >&2; exit 1 ;;
    esac
    ;;
esac
STUB
chmod +x "${work}/bin/docker"

run() {
  rm -f "${work}/builds" "${work}/pushes"
  PATH="${work}/bin:${PATH}" STUB_DIR="${work}" MANIFEST="$1" GITHUB_TOKEN=t \
    GITHUB_SHA=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb \
    bash "${script_dir}/publish-image.sh" >"${work}/out" 2>&1
}

run absent
[ -f "${work}/builds" ] && [ -f "${work}/pushes" ] \
  || { echo "an absent tag was not built and pushed" >&2; exit 1; }

run present
[ ! -f "${work}/builds" ] || { echo "an existing tag was rebuilt" >&2; exit 1; }
[ ! -f "${work}/pushes" ] || { echo "an existing tag was pushed over" >&2; exit 1; }
grep -q 'already published at sha256:feedface' "${work}/out" \
  || { echo "the skip did not name the digest" >&2; exit 1; }

if run error; then echo "a registry error was read as an absent tag" >&2; exit 1; fi
[ ! -f "${work}/builds" ] || { echo "a registry error still built" >&2; exit 1; }

echo "publish-image existing-tag rule holds"

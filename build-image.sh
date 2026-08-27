#!/usr/bin/env bash
# Builds the legacy single-container Audit Desk image (SQLite, one uvicorn
# process, no nginx/Postgres/Redis) from the Dockerfile at the project root --
# the one README.md calls "Option A", good for a quick demo/Render-style
# deploy. For real traffic, the docker-compose.yml multi-container stack (or
# the docker-compose.linux.yml overlay on top of it) is the recommended path
# instead -- this is a separate, smaller thing.
#
# Run this ON the Linux machine that has the full project checked out and
# Docker installed -- it needs `frontend/` and `backend/` as build context,
# and a running Docker daemon, neither of which is available from where this
# script was generated.
#
# Usage:
#   chmod +x build-image.sh
#   ./build-image.sh                          # build only, tag audit-desk:latest
#   ./build-image.sh --save                   # also export a portable .tar.gz
#   ./build-image.sh myname:v1                # build with a custom tag
#   ./build-image.sh --platform=linux/amd64   # cross-build for a specific arch
#                                              # (e.g. building on an ARM machine
#                                              # for a plain amd64 Linux server --
#                                              # needs Docker's buildx/QEMU set up;
#                                              # omit this to build natively for
#                                              # whatever this machine already is)
set -euo pipefail

TAG="audit-desk:latest"
SAVE=0
PLATFORM=""
for arg in "$@"; do
  case "$arg" in
    --save) SAVE=1 ;;
    --platform=*) PLATFORM="${arg#--platform=}" ;;
    *) TAG="$arg" ;;
  esac
done

# Run from the project root (same folder as the Dockerfile), regardless of
# where this script itself lives.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -f "$SCRIPT_DIR/Dockerfile" ] && [ -d "$SCRIPT_DIR/frontend" ]; then
  ROOT_DIR="$SCRIPT_DIR"
else
  ROOT_DIR="$(pwd)"
fi
cd "$ROOT_DIR"

if [ ! -f Dockerfile ] || [ ! -d frontend ] || [ ! -d backend ]; then
  echo "Run this from the project root (needs ./Dockerfile, ./frontend, ./backend here)."
  echo "Currently in: $ROOT_DIR"
  exit 1
fi

if ! command -v docker >/dev/null 2>&1; then
  echo "Docker isn't installed -- see REQUIREMENTS.md for the install command."
  exit 1
fi
if ! docker info >/dev/null 2>&1; then
  echo "Docker daemon isn't reachable (not running, or this user isn't in the"
  echo "'docker' group). Try: sudo systemctl start docker"
  exit 1
fi

PLATFORM_ARGS=()
if [ -n "$PLATFORM" ]; then PLATFORM_ARGS=(--platform "$PLATFORM"); fi

echo "Building $TAG from ./Dockerfile${PLATFORM:+ (--platform $PLATFORM)}..."
docker build "${PLATFORM_ARGS[@]}" -t "$TAG" -f Dockerfile .
echo
echo "Built: $TAG"
docker image inspect "$TAG" --format 'Size: {{.Size}} bytes'

if [ "$SAVE" = "1" ]; then
  OUT="$(echo "$TAG" | tr '/:' '__').tar.gz"
  echo
  echo "Exporting to $OUT (for copying to another machine / docker load there)..."
  docker save "$TAG" | gzip > "$OUT"
  echo "Saved: $ROOT_DIR/$OUT ($(du -h "$OUT" | cut -f1))"
  echo "On the other machine:  gunzip -c $OUT | docker load"
fi

echo
echo "============================================"
echo "  Run it (needs a real AUTH_SECRET_KEY -- the"
echo "  Dockerfile does not set one, and the app"
echo "  refuses to start without it; README.md's own"
echo "  quick-start command omits this and will crash"
echo "  on startup without it):"
echo
echo "    docker run -d --name audit-desk -p 8000:8000 \\"
echo "      -e AUTH_SECRET_KEY=\"\$(openssl rand -hex 32)\" \\"
echo "      $TAG"
echo
echo "  Then open http://<this-machine's-address>:8000"
echo
echo "  This is the 'quick demo' path by design (matches README.md's"
echo "  Option A / the Render free-tier deploy): it's SQLite inside"
echo "  the container with no volume, so 'docker rm' this container"
echo "  loses the data and 'docker run' a fresh one re-seeds a new"
echo "  50-project demo dataset (~30s) from scratch -- there's no"
echo "  built-in place to persist it across recreations, and adding"
echo "  one would need app/Dockerfile changes this script doesn't"
echo "  make. For real data that needs to survive container restarts,"
echo "  use the docker-compose.yml stack (Postgres, a real volume)"
echo "  instead -- see docker-compose.linux.yml for the Linux/IP"
echo "  overlay on top of it."
echo "============================================"

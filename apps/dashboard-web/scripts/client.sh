#!/bin/sh
# Generate the TypeScript client from the API's own schema.
#   write: replace src/client
#   check: generate a copy and fail if src/client differs from it
set -eu
cd "$(dirname "$0")/.."
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
uv run --no-sync python -m dashboard.openapi > "$work/openapi.json"
npx --no-install openapi-ts --input "$work/openapi.json" --output "$work/client" --silent --no-log-file
if [ "$1" = write ]; then
  rm -rf src/client
  mv "$work/client" src/client
elif ! diff -r src/client "$work/client"; then
  echo "src/client is out of date: run npm run client" >&2
  exit 1
fi

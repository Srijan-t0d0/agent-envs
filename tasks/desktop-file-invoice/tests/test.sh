#!/bin/sh
# Harbor verifier for desktop-file-invoice. DesktopEnvironment runs this on the host, only
# after the desktop was frozen, read and removed, and only if it matches this file
# byte for byte. It sets DESKTOP_PYTHON, DESKTOP_ATTEMPT and DESKTOP_REWARD.
set -eu
exec "$DESKTOP_PYTHON" -m harness.desktop_verify --task invoice \
  --attempt "$DESKTOP_ATTEMPT" --reward "$DESKTOP_REWARD"

#!/bin/sh
# Harbor verifier for desktop-invoice-handoff. DesktopEnvironment runs this on the host, only
# after the desktop was frozen, read and removed, and only if it matches this file
# byte for byte. It sets DESKTOP_PYTHON, DESKTOP_ATTEMPT and DESKTOP_REWARD.
set -eu
exec "$DESKTOP_PYTHON" -m chatter_rollout.verify --scenario invoice-handoff-v1 \
  --attempt "$DESKTOP_ATTEMPT" --reward "$DESKTOP_REWARD"

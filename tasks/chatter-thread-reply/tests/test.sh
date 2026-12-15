#!/bin/sh
# Harbor verifier for chatter-thread-reply. ChatterEnvironment runs this on the host only
# after the attempt has stopped every writer and saved its SQL snapshots, and
# only if it matches this file byte for byte. It sets CHATTER_PYTHON (the
# runner's interpreter), CHATTER_ATTEMPT (the attempt directory) and
# CHATTER_REWARD (where Harbor reads reward.txt).
set -eu
exec "$CHATTER_PYTHON" -m chatter_rollout.verify --scenario thread-reply-v1 \
  --attempt "$CHATTER_ATTEMPT" --reward "$CHATTER_REWARD"

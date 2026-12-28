#!/bin/bash
set -euo pipefail
mkdir -p /logs/verifier
# A crash would look like an agent that did nothing, so it gets no reward.
if [ -e /world/server-stopped ]; then
  echo "not graded: the CaseOps server stopped, $(cat /world/server-stopped)"
  exit 1
fi
python /tests/verify.py /world/world.db > /logs/verifier/reward.json
cat /logs/verifier/reward.json

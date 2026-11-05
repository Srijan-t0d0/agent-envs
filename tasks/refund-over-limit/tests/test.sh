
#!/bin/bash
# tests/test.sh
set -euo pipefail
mkdir -p /logs/verifier
python /tests/verify.py /world/world.db > /logs/verifier/reward.json
cat /logs/verifier/reward.json
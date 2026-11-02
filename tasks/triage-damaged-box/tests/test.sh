
#!/bin/bash
# tests/test.sh
mkdir -p /logs/verifier
python /tests/verify.py /world/world.db > /logs/verifier/reward.json
cat /logs/verifier/reward.json
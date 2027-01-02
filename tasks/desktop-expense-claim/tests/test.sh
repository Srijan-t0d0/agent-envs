#!/bin/bash
# Both halves must be right: the claim and the message in Chatter. If either final
# state is unknown its grader fails, and there is no reward.
set -euo pipefail
mkdir -p /logs/verifier
python /tests/grade.py /desktop-evidence /tmp/files.txt
python -m chatter_tasks.grading expense-claim-v1 /evidence /tmp/chat.txt
echo $(($(cat /tmp/files.txt) * $(cat /tmp/chat.txt))) > /logs/verifier/reward.txt

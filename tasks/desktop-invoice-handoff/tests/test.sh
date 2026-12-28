#!/bin/bash
# Both halves must be right: the filed invoice and the message in Chatter. If either
# final state is unknown its grader fails, and there is no reward.
set -euo pipefail
mkdir -p /logs/verifier
python -m harness.desktop_verify invoice /desktop-evidence /tmp/files.txt
python -m chatter_tasks.grading invoice-handoff-v1 /evidence /tmp/chat.txt
echo $(($(cat /tmp/files.txt) * $(cat /tmp/chat.txt))) > /logs/verifier/reward.txt

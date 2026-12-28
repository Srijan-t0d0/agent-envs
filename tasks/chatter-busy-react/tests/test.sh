#!/bin/bash
mkdir -p /logs/verifier
python -m chatter_tasks.grading busy-react-v1 /evidence /logs/verifier/reward.txt

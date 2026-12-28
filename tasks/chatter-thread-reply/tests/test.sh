#!/bin/bash
mkdir -p /logs/verifier
python -m chatter_tasks.grading thread-reply-v1 /evidence /logs/verifier/reward.txt

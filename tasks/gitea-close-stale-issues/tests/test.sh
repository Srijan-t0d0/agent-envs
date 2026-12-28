#!/bin/bash
mkdir -p /logs/verifier
python -m gitea_world.grading close-stale-issues \
    /world/data/gitea.db /seed/gitea.db /evidence/outages.log /logs/verifier

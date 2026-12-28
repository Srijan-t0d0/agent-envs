#!/bin/bash
mkdir -p /logs/verifier
python -m gitea_world.grading weekly-review \
    /world/data/gitea.db /seed/gitea.db /evidence/outages.log /logs/verifier

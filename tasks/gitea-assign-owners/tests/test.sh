#!/bin/bash
mkdir -p /logs/verifier
python -m gitea_world.grading assign-owners \
    /world/data/gitea.db /seed/gitea.db /evidence/outages.log /logs/verifier

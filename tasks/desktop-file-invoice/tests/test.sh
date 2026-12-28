#!/bin/bash
mkdir -p /logs/verifier
python -m harness.desktop_verify invoice /desktop-evidence /logs/verifier/reward.txt

#!/bin/bash
# Remove the local cluster and its registry, with everything in them.
set -euo pipefail
cd "$(dirname "$0")/../../.."
KUBECONFIG="$PWD/runs/kind/config" kind delete cluster --name rollout
docker rm --force --volumes rollout-registry

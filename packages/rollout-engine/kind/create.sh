#!/bin/bash
# A local cluster and an image registry, both in Docker.
#   packages/rollout-engine/kind/create.sh
#   packages/rollout-engine/kind/delete.sh
# The cluster's settings go to runs/kind/config; ~/.kube/config is not changed.
set -euo pipefail
cd "$(dirname "$0")/../../.."
export KUBECONFIG="$PWD/runs/kind/config"
mkdir -p runs/kind

docker inspect rollout-registry >/dev/null 2>&1 ||
  docker run --detach --name rollout-registry --publish 127.0.0.1:5001:5000 registry:2
kind get clusters | grep -qx rollout || kind create cluster --name rollout --wait 120s
docker network connect kind rollout-registry 2>/dev/null || true

# On the node, localhost is the node itself, so say where the registry really is.
docker exec rollout-control-plane sh -c '
  mkdir -p /etc/containerd/certs.d/localhost:5001
  echo "[host.\"http://rollout-registry:5000\"]" >/etc/containerd/certs.d/localhost:5001/hosts.toml'

# Only a machine can limit the processes of a pod, and a desktop asks for this limit.
docker exec rollout-control-plane sh -c '
  grep -q ^podPidsLimit: /var/lib/kubelet/config.yaml || {
    echo "podPidsLimit: 512" >>/var/lib/kubelet/config.yaml
    systemctl restart kubelet
  }'

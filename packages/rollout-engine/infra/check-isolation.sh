#!/bin/bash
# Prove that a cluster enforces NetworkPolicy, and does so from a pod's first moment.
#   KUBECONFIG=runs/eks/config packages/rollout-engine/infra/check-isolation.sh
# Without enforcement nothing else fails: the agent could quietly open the database.
set -euo pipefail
: "${KUBECONFIG:?name the file that describes the cluster}"
namespace=isolation-check
image=public.ecr.aws/docker/library/busybox:1.37

kubectl create namespace $namespace
trap 'kubectl delete namespace $namespace --wait=false' EXIT

kubectl apply --namespace $namespace --filename - <<EOF
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: {name: closed}
spec: {podSelector: {}, policyTypes: [Ingress, Egress]}
---
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: {name: members}
spec:
  podSelector: {matchLabels: {member: "yes"}}
  policyTypes: [Ingress, Egress]
  ingress: [{from: [{podSelector: {matchLabels: {member: "yes"}}}]}]
  egress: [{to: [{podSelector: {matchLabels: {member: "yes"}}}]}]
EOF

# Pods made directly and without a hyphen in their names, as the engine makes them.
start() { kubectl run "$1" --namespace $namespace --image $image --restart Never "${@:2}"; }

start database --labels member=yes --command -- sh -c 'echo ok >/tmp/index.html; httpd -f -p 8080 -h /tmp'
kubectl wait --namespace $namespace --for condition=Ready pod/database --timeout 120s
address=$(kubectl get pod database --namespace $namespace --output 'jsonpath={.status.podIP}')

try="for i in \$(seq 15); do wget -q -T 1 -O /dev/null http://$address:8080 && echo reached; sleep 0.2; done; true"
start friend --labels member=yes --command -- sh -c "$try"
start stranger --command -- sh -c "$try"
kubectl wait --namespace $namespace --for 'jsonpath={.status.phase}=Succeeded' \
  pod/friend pod/stranger --timeout 180s

friend=$(kubectl logs friend --namespace $namespace | grep -c reached || true)
stranger=$(kubectl logs stranger --namespace $namespace | grep -c reached || true)
echo "of 15 tries, the member of the network got through $friend times and the stranger $stranger times"
if [ "$friend" -eq 0 ]; then
  echo "NO ANSWER: nothing got through, so this says nothing about the rules"
  exit 1
fi
if [ "$stranger" -ne 0 ]; then
  echo "NOT ISOLATED: do not run attempts in this cluster"
  exit 1
fi
echo "ISOLATED"

#!/bin/sh
set -eu
base=harbor-prebuilt:harbor-docker-egress-control-sidecar--e9f39ce1643ee690
expected=sha256:3411cd97580161625d2ec2d00ccc9b70cd809ae4834b6b14eeaa58077c06d0ac
[ "$(docker image inspect "$base" --format '{{.Id}}')" = "$expected" ]
[ "$(docker image inspect "$base" --format '{{.Architecture}}')" = arm64 ]
exec docker build --pull=false --platform linux/arm64 -t harness-desktop-firewall:local "$(dirname "$0")"

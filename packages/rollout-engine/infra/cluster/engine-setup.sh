#!/bin/bash
# Runs once, as root, when the engine's machine first starts. The versions are fixed and
# their contents checked. /var/lib/engine-ready appears only if everything worked.
set -euo pipefail

fetch() { # fetch URL SHA256 FILE
  curl --fail --silent --show-error --location --retry 5 --output "$3" "$1"
  echo "$2  $3" | sha256sum --check --quiet
}

dnf install --assumeyes docker git tar gzip
plugins=/usr/local/lib/docker/cli-plugins
mkdir -p $plugins
fetch https://github.com/docker/buildx/releases/download/v0.39.1/buildx-v0.39.1.linux-arm64 \
  05c88e0f9152825e609a1cdb391faf14d5f94d23d071eaecb87bae69d98da8b8 $plugins/docker-buildx
fetch https://github.com/docker/compose/releases/download/v5.8.1/docker-compose-linux-aarch64 \
  e169103deb35aa6633a78eca0a2a0658275d573dd689a33c839c71badfa00cce $plugins/docker-compose
fetch https://dl.k8s.io/release/v1.36.8/bin/linux/arm64/kubectl \
  3ad73beb978d0457a1f5368c79dd8bbc0b2205bce24ed74c7a14c305bb7b7beb /usr/local/bin/kubectl
fetch https://github.com/astral-sh/uv/releases/download/0.14.0/uv-aarch64-unknown-linux-gnu.tar.gz \
  8c02faed8eca1fba99194a9ee56c4795ff78d894bb28559cc2898257d7a88fef /tmp/uv.tar.gz
tar --extract --gzip --file /tmp/uv.tar.gz --directory /usr/local/bin --strip-components 1
chmod 755 $plugins/* /usr/local/bin/kubectl

systemctl enable --now docker
usermod --append --groups docker ec2-user
touch /var/lib/engine-ready

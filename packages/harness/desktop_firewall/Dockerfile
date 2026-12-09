# Harbor 0.25.0's already-local native ARM64 egress sidecar.
# build.sh verifies this local tag's immutable identity before invoking BuildKit.
FROM harbor-prebuilt:harbor-docker-egress-control-sidecar--e9f39ce1643ee690
# Keep Harbor's scripts/config unchanged but put mutable policy state on bounded tmpfs.
RUN rm /opt/egress-sidecar/allowlist.txt && ln -s /tmp/allowlist.txt /opt/egress-sidecar/allowlist.txt

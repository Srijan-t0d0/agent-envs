# Follow-up: Harbor network policy and Docker internal publication

Historical research checkpoint. The user subsequently approved this route;
see [completed milestone report](../../packages/harness/reports/desktop-executor.md) for enforcement and runtime evidence.

Research date: 2026-11-12. Read-only investigation; no runtime changes.

## Corrected diagnosis

The failed direct publication is consistent with deliberate Docker Engine behavior,
not evidence that Docker Desktop needs repair. Moby's `daemon/network.go`, function
`buildPortsRelatedCreateEndpointOptions`, says port mapping applies only to
non-internal networks and returns without adding mappings when `n.Internal()`.
This explains requested `HostConfig.PortBindings` with empty effective
`NetworkSettings.Ports` in our receipts. This source was read on mutable `master`,
not proven to be the exact source of the installed Docker Desktop binary. A
`v29.7.2` raw-source URL was unavailable. The observed runtime behavior independently
matches that code path.

Source: https://github.com/moby/moby/blob/master/daemon/network.go

Do not confuse `--internal` with the additional Docker bridge gateway mode
`isolated`; the latter is a distinct option and was not set in our probe.

Docs: https://docs.docker.com/engine/network/port-publishing/

## Harbor does support network policy

Harbor docs specify `public`, `no-network`, and `allowlist`, with `allowed_hosts`
and optional agent/verifier phase overrides. An empty allowlist is documented as
denying egress. Docker enforcement uses an nftables/transparent-proxy sidecar and
requires kernel feature support; it is not simply an internal bridge flag.

Reviewed upstream main resolved to commit
`feea734de84bf2479b329dc6315a6d98d1596f4f`. Also inspected the installed Harbor
`0.25.0` package in the original workspace virtual environment.

Sources:
- https://github.com/harbor-framework/harbor/blob/feea734de84bf2479b329dc6315a6d98d1596f4f/docs-mintlify/tasks/network-policies.mdx
- https://github.com/harbor-framework/harbor/blob/feea734de84bf2479b329dc6315a6d98d1596f4f/src/harbor/environments/docker/docker.py
- https://github.com/harbor-framework/harbor/blob/feea734de84bf2479b329dc6315a6d98d1596f4f/src/harbor/environments/docker/docker-compose-egress-control.yaml
- https://github.com/harbor-framework/harbor/blob/feea734de84bf2479b329dc6315a6d98d1596f4f/src/harbor/environments/docker/harbor-docker-egress-control-sidecar/bin/network-policy

## Why it is not an automatic drop-in

The egress sidecar requests `NET_ADMIN` and `NET_RAW`. Eligible task containers
share its network namespace, while keeping separate process/container boundaries.
That is a different runtime boundary from our dropped-capability desktop proposal
and needs explicit review under the milestone's privileged-access stop condition.
No such sidecar was started during this investigation.

The inspected policy script's `deny-all` message precisely says **deny all
controlled TCP egress**. Its nftables rules explicitly permit configured DNS,
ICMP/ICMPv6 and local destinations. Therefore an empty host allowlist must not be
presented as strict all-protocol outbound denial for this task without additional
analysis and tests. Published observer reply traffic is also not established by
these docs; no authenticated noVNC topology was tested.

Conclusion: user was correct that Harbor offers network controls. My earlier
reasoning should have examined these existing controls before proposing a custom
relay. Their existence does not yet establish a compliant, working observer plus
egress-denial configuration for this milestone. Harbor integration remains out of
scope; its implementation can inform a narrow sibling executor design.

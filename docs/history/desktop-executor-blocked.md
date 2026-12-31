# Disposable desktop milestone: stopped at runtime topology gate

**Historical checkpoint, superseded:** the user approved the Harbor sidecar route.
See [completed milestone report](../../packages/harness/reports/desktop-executor.md) for the final implementation and checks.

Date: 2026-11-12. Base commit: `fdc893c`.
Worktree: a separate git worktree.
Branch: `desktop-executor`. Original worktree was clean and remains unchanged.

## Decision

**Blocked; desktop executor not implemented.** The required isolated-network plus
loopback-observer topology failed before building a desktop image. No restart,
admin change, privileged container, host networking, or weaker-isolation fallback
was attempted. This result does not prove that every alternative design is
impossible; it proves that the declared direct-publication topology does not work
on this runtime. Per the requested stop boundary, further topology changes need
review before implementation continues.

## Inspected scope and proposed boundary

Read `visual.py`, `loop.py`, `evidence.py`, `browser_protocol.py`, the visual and
visual CLI tests, both root and harness `pyproject.toml`, and Chatter rollout's
`attempt.py`. Also inspected the bounded Docker command/output helpers in
`code_container.py`. Existing visual mode uses browser CSS coordinates and must
remain unchanged.

Proposed additions were `harness/desktop.py`, `harness/desktop_cli.py`, a
`packages/harness/desktop_image/` directory, `test_desktop.py`, and documentation
and reports. Host lifecycle/verifier; native ARM64 container; 1280×720 X11
capture/input; non-root, read-only root, bounded writable tmpfs, dropped
capabilities, no-new-privileges, CPU/memory/PID limits, dedicated internal network,
random loopback authenticated view-only noVNC. No Chatter dependency or generic
executor refactor. Only the pre-implementation probe and this report were added.

## Runtime and reproducible probe

- Host: macOS ARM64; Docker context `desktop-linux`.
- Docker Desktop `4.86.0 (236216)`; Engine `29.7.2`, API `1.55`, Linux ARM64.
- Used an already-local native ARM64 Python image; no image build or pull.
- Immutable image: `sha256:b18b261e1b4974b4f321451ad5251ded85abb22c2b8b262da527dda1d031ab30`.
- Image manifest: `sha256:b224e2fe306f9d303251ada22961635e5b52a69c0414a0050611be31c59f5f5b`.
- Python `3.12.16`, Debian trixie-slim. This is a topology probe, not the proposed
  desktop image or an authenticated observer implementation.

From the new worktree:

```sh
PYTHONPATH=packages/harness/src \
  .venv/bin/python \
  packages/harness/reports/desktop-topology-probe.py \
  runs/desktop-topology-confirmation
```

The output directory must not already exist. The actual runs used
`runs/desktop-topology-gate` and `runs/desktop-topology-confirmation`.
Both commands exited **1**. Raw receipts and inspect output are copied into
`desktop-topology-evidence/` next to this report; `runs/` itself is ignored.

The probe persists owned names before provisioning. It creates an internal
bridge and a bounded Python HTTP fixture with these settings:

```text
--user 1000:1000 --read-only --cap-drop ALL
--security-opt no-new-privileges:true
--memory 128m --memory-swap 128m --cpus 0.5 --pids-limit 32
--tmpfs /tmp:rw,nosuid,nodev,noexec,size=16m,mode=1777
--publish 127.0.0.1::6080 --network <owned-internal-network>
```

No host mounts or credential forwarding. The synthetic HTTP process is only a
publication probe; it contains no application or private data.

## Results

The first run started successfully but found an empty effective port-binding
list and raised `IndexError` when looking for its assigned port. The confirmation
probe instead polls inspect with a 12-second deadline, retaining the reason
`NoEffectivePortBinding`; it ends with `TimeoutError`.

Both runtime snapshots show:

```json
"HostConfig.PortBindings": {
  "6080/tcp": [{"HostIp": "127.0.0.1", "HostPort": ""}]
},
"NetworkSettings.Ports": {"6080/tcp": []}
```

The container is running, and its network has no default gateway. The confirmation
network inspect records `Internal: true`. Requested non-root user, limits,
read-only root, dropped capabilities, no-new-privileges, and absence of host
mounts are recorded in the runtime inspect. No in-guest cgroup/security audit was
completed: these are Docker configuration observations, not full isolation proof.

Confirmation outbound TCP probes, each bounded to one second:

| Destination | Result |
| --- | --- |
| `1.1.1.1:443` | `OSError` (no connection) |
| `host.docker.internal:3128` | `gaierror` (no resolution) |
| `192.168.65.254:3128` | `OSError` (no connection) |

These limited negative probes are **not** a comprehensive egress security claim.
Observer reachability failed at publication: there was no assigned host endpoint
to request. No claim is made that a real noVNC view or screenshot was produced.

## Ownership and post-run audit

| Probe | Container ID | Network ID |
| --- | --- | --- |
| Initial | `24b91888ab1f0f29e345b56f214a672edae2dc6cad53a4857fb9bda1ba06d468` | `c37630ab0948b70935362bc13dd15390582d9f4927f7e857baae3346e799c2de` |
| Confirmation | `856cf1a284865cd5a46788cccd3f28033dfa5cc4a8753e0b2bf75acb19792a94` | `b4ede10bd09fef125b4957caea2e14f623b5898632798de46fb2239818df2d59` |

Each receipt records zero cleanup errors and empty remaining-container and
remaining-network lists after exact-ID removal. A final label-wide audit also
found no `desktop.probe` containers or networks. All twelve original running
service IDs were unchanged, including `chatter-pg` and the eleven Supabase
containers. No global prune or service stop was run.

The probe is diagnostic code, not a production lifecycle/recovery implementation.
It does not establish cancellation or crash recovery. Its HTTP fixture uses no
authentication because no desktop or private data exists in this gate; it must
not be reused as the acceptance observer.

## Checks and deliberately incomplete work

```sh
.venv/bin/ruff format \
  packages/harness/reports/desktop-topology-probe.py
.venv/bin/ruff check \
  packages/harness/reports/desktop-topology-probe.py
.venv/bin/python -m py_compile \
  packages/harness/reports/desktop-topology-probe.py
```

Formatting, lint, and compile checks passed. No runtime source, existing callers,
package configuration or dependency lockfiles changed.

Not run because the runtime gate stopped implementation: image build, source
reference revision research, actual desktop/noVNC readiness, typed executor and
its offline unit tests, native-file workflow, independent grading, negative
controls, paired-world/reset tests, cancellation/action-timeout/startup-failure
matrix, driver-kill/recovery, and the existing offline regression suite. There
are no screenshots, grades or model-ability claims. No paid/provider/model runs.

Next decision: review a topology that preserves enforced outbound denial and
loopback-only observation on this Docker Desktop runtime, or explicitly authorize
an environment change. Do not silently attach an external network or use host
networking to work around this result.

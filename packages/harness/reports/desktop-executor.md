# Disposable desktop executor — first milestone

**Result: scripted executor/lifecycle proof passed. No model ability is claimed.**

The links into `desktop-evidence/` work only where the checks ran: git does not keep that folder.

Date: 2026-11-12. Worktree:
a separate git worktree, branch `desktop-executor`,
base `fdc893c`.

## Scope and boundary

Added a narrow X11 sibling executor, not a generic executor framework. Existing
`visual.py`, browser permissions, Provider interface and callers are unchanged.
No Chatter, queue, Harbor adapter or remote-deployment integration.

Implementation:
- `desktop.py`: strict action models, sequential input, fixed PNG validation,
  bounded Docker transport and host byte verifier.
- `desktop_runtime.py`: durable ownership, Harbor firewall boundary, setup,
  synchronized writer freeze, trusted fixed-file reader and explicit recovery.
- `desktop_check.py`, `desktop_faults.py`, `desktop_cli.py`: deterministic proof,
  negative/paired controls, fault matrix and explicit commands.
- `desktop_image/`, `desktop_firewall/`: pinned native ARM64 fixture images.
- Four desktop test files, `DESKTOP.md`, this report and saved evidence.
- `harness[desktop]` declares two already-resolved packages used by observer
  checks. `uv lock --offline` changed only extra metadata; no versions upgraded.

The actor receives only an action callable. X11 tools receive literal argv or
stdin; there is no Page.mouse, Page.keyboard, DOM, selector or acting shell tool.
Trusted host administration still uses Docker exec. A full-desktop actor could
open a terminal through GUI input; effective isolation cannot depend on the
absence of a shell tool.

Runtime protections and commands are documented in [DESKTOP.md](../DESKTOP.md).
The desktop is non-root, default seccomp, no-new-privileges, no capabilities,
read-only root, bounded fresh home/workspace/tmpfs, 256 MiB/no swap, 0.5 CPU and
128 PIDs. No host home/repo/X/socket/credential mounts. One dedicated network per
attempt shares the trusted firewall's network namespace only. The firewall alone
has NET_ADMIN/NET_RAW; no container uses `--privileged`.

### Harbor route, not an isolation downgrade

The initial direct `--internal` network publication did not work. Docker's source
explicitly skips port mapping on internal networks. That was not a restart issue.
After user approval, the fixture reused Harbor 0.25.0's existing egress-control
sidecar, with its own `no-network` policy still active. A small additional nft
policy closes Harbor's DNS/ICMP/local exemptions and permits only incoming noVNC
replies plus the private local VNC flow. The desktop starts only after those
rules are installed. A reviewed rootfs/config fingerprint is checked before
sidecar capabilities are granted.

Only noVNC port 6080 is published on random 127.0.0.1. VNC binds to namespace
loopback, uses per-attempt password authentication and is always view-only.
Authentication and display dimensions were exercised through the published
websocket. An attempted observer key event must not prefix the saved note.
Passwords were sent through stdin, excluded from evidence and never put in URLs
or process arguments. Static noVNC assets themselves are public; framebuffer
access is authenticated. Legacy VNC auth is not a production security design.

This is a bounded synthetic Docker Desktop fixture, **not hostile-code security
or one VM per attempt**.

## Build identity and versions

Host/daemon: macOS ARM64; Docker Desktop `4.86.0 (236216)`, Engine `29.7.2`, API
`1.55`, Linux ARM64 kernel `6.12.76-linuxkit`. Kernel probe verified
`CONFIG_NFT_FIB_INET=y`; no Docker restart or admin settings change was needed.

| Component | Immutable identity |
| --- | --- |
| Desktop | `sha256:e988141cd30d42f7056b8bc146e25ba6755ce88078742b45451d1033ac0f5214` |
| Desktop base / trusted reader | `sha256:b18b261e1b4974b4f321451ad5251ded85abb22c2b8b262da527dda1d031ab30` |
| Firewall derivative | `sha256:35aaec4785f8399ad2a62017d4382dd253c4f38c925c9cd6ae30e396eb1a50f2` |
| Local Harbor sidecar base | `sha256:3411cd97580161625d2ec2d00ccc9b70cd809ae4834b6b14eeaa58077c06d0ac` |
| Reviewed firewall config/rootfs fingerprint | `5611baba8ef4a5ffa3982625b430b1be31f7a3f880d479497d912ea7d81cf5d6` |

The signed Debian snapshot is `20261101T000000Z`, trixie/main. The desktop base is
Python 3.12.16 / Debian trixie-slim. Resolved apt versions include Xvfb
`2:21.1.16-1.3+deb13u3`, Openbox `3.6.1-12+b2`, Mousepad `0.6.3-1`, xdotool
`1:3.20160805.1-5.1`, scrot `1.12.1-1`, x11vnc `0.9.17-1`, noVNC `1:1.6.0-2`,
websockify `0.12.0+dfsg1-4+b1` and xclip `0.13-4+b2`. The complete resolved list
is in the image and the saved A `image-versions.json`.

The firewall base is an already-local Harbor image, not a published pull target.
The build script intentionally fails if that local identity differs. Portability
of rebuilding that base on another machine has not been established.

Reference inspected, not copied: Anthropic quickstarts resolved to
`4a4224bdf0e9cfb3332167b69c90457403813625` (repository redirects to
`anthropics/claude-quickstarts`). Inspected the Dockerfile and computer tool at
that revision, including X11/scrot plumbing and its scaling path. This fixture
uses neither its shell interface/scaling nor passwordless sudo/provider policy.
Harbor upstream docs/source were inspected at
`feea734de84bf2479b329dc6315a6d98d1596f4f`; runtime code came from installed 0.25.0.
See [network research](../../../docs/history/desktop-network-research.md) for source links.

## Exact proof command and result

From the new worktree, using the existing environment without modifying it:

```sh
export PYTHONPATH="$PWD/packages/harness/src:$PWD/packages/caseops/src:$PWD/packages/chatter/src:$PWD/packages/chatter-rollout/src"
PY=.venv/bin/python

docker build --platform linux/arm64 -t agent-desktop:local packages/harness/desktop_image
sh packages/harness/desktop_firewall/build.sh

"$PY" -m harness.desktop_cli check --desktop-approved \
  --image sha256:e988141cd30d42f7056b8bc146e25ba6755ce88078742b45451d1033ac0f5214 \
  --firewall-image sha256:35aaec4785f8399ad2a62017d4382dd253c4f38c925c9cd6ae30e396eb1a50f2 \
  --artifacts runs/desktop-final-proof
```

**Exit 0:** acceptance passed, failure matrix passed, final owned-resource audit
empty. The safe evidence copy is
[`desktop-evidence/verified/check.json`](desktop-evidence/verified/check.json).
Original private runs retain observer passwords; the saved report copy excludes
every `.observer-password` file.

## Readable trajectory: A

Attempt `aef74c94fcb04913991db1724162b1b9`.
[Action JSONL](desktop-evidence/verified/acceptance/aef74c94fcb04913991db1724162b1b9/trajectory.jsonl).
Every image is whole-display 1280×720, `desktop_pixels`, without resampling.

| Sequence | Executor action | Observation |
| --- | --- | --- |
| 0 | Trusted setup: blank editor at fixed position | [Initial](desktop-evidence/verified/acceptance/aef74c94fcb04913991db1724162b1b9/obs-0001.png) |
| 1 | Click editor content `(200,180)` | [Focused](desktop-evidence/verified/acceptance/aef74c94fcb04913991db1724162b1b9/obs-0002.png) |
| 2 | Literal synthetic note, including quotes/newlines/Unicode | [Typed](desktop-evidence/verified/acceptance/aef74c94fcb04913991db1724162b1b9/obs-0003.png) |
| 3 | Ctrl+S | [Native Save As dialog](desktop-evidence/verified/acceptance/aef74c94fcb04913991db1724162b1b9/obs-0004.png) |
| 4 | Type `/workspace/note.txt` into Name | [Path entered](desktop-evidence/verified/acceptance/aef74c94fcb04913991db1724162b1b9/obs-0005.png) |
| 5 | Click native Save `(1047,692)` | [Saved editor](desktop-evidence/verified/acceptance/aef74c94fcb04913991db1724162b1b9/obs-0006.png) |
| 6 | Wait 500 ms | [Settled](desktop-evidence/verified/acceptance/aef74c94fcb04913991db1724162b1b9/obs-0007.png) |
| Final | Drain action lock, final capture, freeze writers | [Final](desktop-evidence/verified/acceptance/aef74c94fcb04913991db1724162b1b9/obs-0008.png) |

Pixel changes after literal type, the save shortcut and native Save click were
asserted and saved in `visible-changes.json`. No screenshot substitutes for grading.

All desktop processes were **paused**, not yet terminated, before the file read.
A separate trusted, network-disabled, non-root reader joined the frozen PID
namespace to read only the fixed workspace file. This preserves bounded tmpfs;
Docker cp did not see that mount in an earlier run. No expected bytes enter the
reader. Host validation rejects wrong paths/types/symlinks/extra archive entries,
bounds the stream and compares exact UTF-8 bytes. The copied file is 85 bytes:

```text
Synthetic desktop fixture.
Quoted: "hello" and 'world'.
Unicode: café — 日本語
```

It includes the final LF. [Independent grade](desktop-evidence/verified/acceptance/aef74c94fcb04913991db1724162b1b9/grade.json)
is **pass**, not an inference from the editor title. Some CJK glyphs render as
fallback boxes in this minimal image; the Japanese UTF-8 bytes are correct.

## Negative controls and paired worlds

[Acceptance receipt](desktop-evidence/verified/acceptance/acceptance.json).
Full container/network/reader identities are in each `attempt.json` and the
[all-attempt resource audit](desktop-evidence/resource-audit.json).

| World/control | Attempt | Result |
| --- | --- | --- |
| A | `aef74c94fcb04913991db1724162b1b9` | Exact 85-byte note passes |
| B, live concurrently with A | `09bec9931276492f8444feafb6e7d75e` | Workspace stays empty and editor untitled while A writes; after A removal, B saves its own exact 20-byte note |
| Fresh C | `1c15559db9654b3ca99c3d4b3812a2a0` | No prior file; saves exact new 15-byte note without selecting away any leaked buffer |
| Do nothing | `831c05e6b9bd4b0393257d3d7cc6e58b` | Rejected: file missing |
| Wrong content | `aae2266f9b4448d6b8074656b05304cf` | Rejected: 22-byte wrong note |

B/C scripts do not clear prior editor content: their exact independent grades
also reject a leaked prior note. B evidence includes its untouched pre-action
screenshot and metadata. Removing A did not affect B's usability.

### Runtime checks

A's real guest reports UID 1000, effective capabilities zero, NoNewPrivs=1,
seccomp=2, memory.max=268435456, memory.swap.max=0, pids.max=128 and
cpu.max=`50000 100000`. Runtime inspect records read-only root, limits, mounts,
network namespace and loopback publication. No host binds exist.

Each network probe has an independent nft default-drop counter measurement:

| Path | Result / packet evidence |
| --- | --- |
| External IPv4 TCP 443 | Connection times out; its packet counted as dropped |
| Docker bridge host TCP | Connection times out; its packet counted as dropped |
| External IPv4 DNS, valid query | Send denied; its packet counted as dropped |
| Docker embedded DNS 127.0.0.11, valid query | Send denied; its packet counted as dropped |
| IPv6 loopback DNS, valid query | Send denied; its packet counted as dropped |
| ICMP echo | Send denied; its packet counted as dropped |
| External IPv6 TCP | No IPv6 route (errno 101); not claimed as an exercised firewall drop |
| Raw socket | Creation denied (errno 1); no packet emitted |

Observer access succeeds while those outbound paths are denied. Saved nft rules
cover both IPv4/IPv6, including forward drop. This is a bounded functional check,
not a comprehensive hostile-code penetration test. See A `isolation.json` and
`firewall-after-probes.nft` for exact per-path receipts.

## Failure handling

[Final matrix](desktop-evidence/verified/failures/failure-matrix.json).

| Case | Input outcome | Final image | Writers frozen / grading | Removal |
| --- | --- | --- | --- | --- |
| Success | Returned | Captured | Confirmed / exact bytes pass | Verified |
| Invalid coordinate | Rejected before dispatch | Captured | Confirmed / absent file rejected | Verified |
| Startup fault after firewall setup | Not dispatched | Unavailable | No desktop writer started / no grade | Verified |
| Action timeout after real type dispatch | Unknown; no replay | Captured | Confirmed / unsaved file absent | Verified |
| Cancellation during in-flight input | Unknown; no replay | Captured | Confirmed / unsaved file absent | Verified |
| Timeout while guest input still running | Unknown; no replay; utility alive at freeze | Captured (pre-freeze) | Confirmed / paste never ran, file absent | Verified |
| Cancellation while guest input still running | Unknown; no replay; utility alive at freeze | Captured (pre-freeze) | Confirmed / paste never ran, file absent | Verified |
| Driver SIGKILL without finally | Last action returned | **Unknown** | Not frozen for grade / **no grade** | Explicit receipt recovery verified |

The timeout/cancellation cases inject a trusted acknowledgement delay **after**
a real type operation; each dispatch occurs once, and further input is rejected.
The in-flight cases (added 2026-12-10, `runs/desktop-gap-fixes-check`) instead
run the real paste behind a guest-side dispatch marker and a 30-second hold, so
the deadline/cancellation lands while the guest operation is still running; the
host confirms the process is alive just before freezing, and the frozen file
proves the paste never happened.
The hard-kill case launches a separate driver process, waits for its post-input
marker, kills it with SIGKILL (return code -9), then calls receipt-based recovery.
It is a real driver-termination test, not a cancellation-only crash-recovery claim.
Its final screenshot/state/grade remain unknown. Recovery removes only its owned
resources, not an unrelated peer or service.

Offline regressions also cover evidence-write failure after input, preservation
of the original input error, no replay after log failure, lock/freeze races,
wrong resource identity, unknown delayed Docker creation, reader transport errors,
wrong firewall content, unverified cleanup/audit failure and transient read-only
readiness polling. A killed Docker CLI is not assumed to cancel the daemon:
pending creation without a reconciled identity remains cleanup-unknown and fails
the check. No scheduler was added.

## Checks and pre-existing failures

| Command/check | Actual result |
| --- | --- |
| `ruff check` on new desktop source/tests/helper/probes | Passed |
| `ruff format` / final format check on desktop files | Passed |
| `mypy --follow-imports=silent` on desktop source/tests | Passed, 9 files |
| `pytest test_desktop.py test_desktop_lifecycle.py test_desktop_cli.py -q` | **53 passed** |
| Explicit opt-in `test_desktop_live.py` | **1 passed**, 112.46 seconds; it ran acceptance and fault matrix |
| Final CLI check above, including refined per-path probes and native Save click | **Exit 0; all gates passed** |
| Clean temporary venv: offline install `packages/harness[desktop]`, imports and in-process VNC cipher self-check | Passed; 33 packages, venv removed |
| Full existing offline suite `pytest -q --tb=short` | **982 passed, 3 failed, 50 skipped**, 71.62 seconds |

The three failures reproduce in the **unchanged original worktree**:
- `test_compose_drafts.py::test_compose_lifecycle_send_and_rollback`
- `test_drafts.py::test_draft_lifecycle_and_races`
- `test_ui.py::test_existing_api_behavior`

They concern Chatter draft shape/API-count assertions. They were not changed or
silenced. Baseline and full-suite output are saved next to this report. The 50
skips are reported, not counted as passing runtime coverage. A clean core/extra
installation was tested without Docker or provider credentials. No paid run or
provider/model task execution occurred.

### Failed development evidence, not hidden retries

`desktop-evidence/development-failures/` preserves separate earlier failures:
- Direct internal-network publication had no effective host port.
- Initial VNC password-file encoding failed the correct-password check; fixed
  its DES key convention, then validated real authentication.
- Docker cp missed the workspace tmpfs; replaced it with frozen trusted reading.
- Two follow-up checks hit bounded startup readiness timeouts. Both cleaned all
  owned resources and returned nonzero. The setup password operation now uses
  the trusted setup cap, and transient read-only readiness timeouts are polled
  within the unchanged 60-second setup deadline rather than treated as input
  failures. An offline regression tests that path; the final complete check passed.
- The first snapshot build exceeded its 240-second build timeout; a bounded
  600-second build completed. No Docker settings or privileges were changed.

These runs do not count as acceptance passes. Startup timing on a loaded Docker
Desktop VM remains a practical risk: the contract is bounded failure plus owned
cleanup, not guaranteed startup under arbitrary host load.

## Final resource audit and limits

[Audit](desktop-evidence/resource-audit.json) inventories 70 desktop lifecycle
receipts across development and checks. It finds **zero** remaining owned
containers, networks or volumes for `harness.desktop`, `desktop.probe` and
`desktop.harbor-probe`. Per-attempt tmpfs disappears with container removal.
Reusable build images/cache remain intentionally; no global prune was run.

All twelve pre-existing service IDs are unchanged: Chatter PostgreSQL and eleven
Supabase containers remain running. No service stop, Docker restart, admin
change, host networking or host-mounted credential/verifier material was used.

**Not claimed/tested:** hostile full-desktop agent resistance, Docker-daemon/VM
crash or machine-power-loss recovery, remote observers, general architecture
support, drag/zoom/scaling, model/tool compatibility or model task ability.
No human review/merge or model-driven run has occurred. After review, the next
step is one bounded model-driven attempt through the existing Provider seam,
with compatibility checked independently.

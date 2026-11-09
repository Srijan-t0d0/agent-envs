# Docker Sandboxes migration verification

## Current boundary

Browser-code now uses a fresh **local Docker Sandbox microVM per attempt**. It
uses standalone `sbx`, not the removed `docker sandbox` command. Visual mode
continues to use a fresh host browser. Existing Harbor integration is unchanged;
no new scheduler or orchestration framework was added.

- `harness/sandbox.py`: pinned shell kit, mountless sandbox creation, scoped
  deny-all network rule, configuration/policy audit, image transfer, UUID-checked
  transport and deletion, and durable recovery journal.
- `harness/code_container.py`: inner fixture, worker, and trusted capture
  containers now use the sandbox's isolated Docker daemon exclusively. There is
  no host-execution fallback. The nested and host Docker daemon IDs must differ.
- `chatter_rollout/code_runtime.py`: the gateway, worker, canary and capture run
  inside that microVM. Its bounded stdio relay stays on the host and forwards
  requests only to the owned Chatter app.
- `chatter_rollout/{attempt,recovery}.py`: recover the sandbox by recorded UUID
  before authoritative SQL grading; uncertain cleanup leaves grade unknown.
  Recovery of older container-only receipts remains supported without enabling
  the old execution backend.

The existing inner containers deliberately remain: they separate untrusted code
from app state and final capture and preserve tested quotas and protocol checks.
The migration adds the outer microVM boundary, rather than deleting those
protections before replacements exist.

## Environment and configuration

Verified on Apple Silicon macOS with **sbx v0.51.0**. The isolated Linux Docker
engine reported **29.9.3 / kernel 7.0.14** during the initial probe. The host
Docker client was **29.7.2**. `sbx` was installed with Docker's Homebrew cask and
signed in by the user. With explicit user approval, the one-time global network
policy was initialized to **balanced**. Each rollout independently adds a scoped
`deny '**'` rule; execution does not modify global policy.

Each sandbox has 2 CPUs and 2 GiB memory, no host workspace/runtime mounts,
shared skills off, and no static MCP servers. The reviewed shell kit digest is
pinned in `sandbox.py`. Worker images are saved from the approved host Docker
context, streamed into the sandbox's private daemon, and checked by immutable
image ID. Initial kit setup may require a manager-side download.

## Checks performed

All model decisions in these checks were scripted; **no paid model calls**.

| Check | Observed result |
| --- | --- |
| Harness + rollout tests without resource opt-in | **288 passed, 49 skipped** |
| Ruff check on both packages | Passed |
| Ruff format check | Passed |
| Strict mypy on both packages' source/tests | Passed, 44 files |
| ty on both packages | Passed |
| Initial real `sbx exec -i` worker probe | 3 NDJSON round trips; stdout/stderr separated; independent final screenshot; inner cleanup complete |
| Real migrated default runtime smoke | Initial image, code execution, final fixture state/image, sandbox deletion passed |
| Browser-code integration: submit/exception/recovery/evidence | Passed, including rerun after final daemon-identity check |
| Browser-code integration: synchronous timeout | Passed; worker removed |
| Browser-code integration: cancellation during execution | Passed; worker removed |
| Standalone owned Chatter browser-code attempt | Completed, independent SQL grade **true**, cleanup **complete**, no residual resources |
| Queued batch: 2 visual + 2 code attempts, 2 slots | Passed; independent fresh worlds and successful grades |
| Supervisor SIGKILL during browser-code execution, followed by recovery | Passed; interrupted state, grade unknown, owned resources removed |
| Diagram HTML self-check and source-link checks | Passed |
| Final sandbox inventory | `sbx ls --json` returned `[]` |
| Caller-owned services | Original Chatter PostgreSQL and all 11 Supabase containers remained running with unchanged IDs |

Standalone Chatter evidence is under:

```text
.local/docker-sandboxes/chatter-attempt-result.json
.local/docker-sandboxes/chatter-attempts/ca74296a2d9e46209398766643a9e0d7/
```

Other verification artifacts:

```text
.local/docker-sandboxes/runtime-smoke.json
.local/docker-sandboxes/pytest-browser/
.local/docker-sandboxes/pytest-chatter/
.local/docker-sandboxes/pytest-final-runtime/
```

The initial transport probe sandbox was removed by its verified identity. No
sandbox or attempt-owned PostgreSQL container remained in the final audit.

## Limits and unverified areas

- The full repository suite, full opt-in resource matrix, frontend suite, and
  paid/live-model runs were not rerun. Skips above are not integration passes.
- Containers inside each sandbox share that microVM's kernel. The outer boundary
  depends on the trusted Docker Sandboxes runtime and its hypervisor.
- Network confinement does not establish UI-only compliance: code can issue
  ordinary HTTP requests to its assigned app.
- A creation interrupted before its UUID is persisted is unresolved, not blanket
  permission for name-based deletion. Cleanup reports the uncertainty and the
  rollout requires operator attention. Name-based CLI operations also have a
  narrow check/use race with another host administrator; UUID checks are not an
  atomic fencing primitive supplied by `sbx`.
- Shell kit/template caches may remain after sandbox removal. They are not
  running attempt resources and are not globally pruned by this implementation.
- Account/subscription requirements are Docker product policy. Only local
  sandbox commands were used; no cloud sandbox was requested.

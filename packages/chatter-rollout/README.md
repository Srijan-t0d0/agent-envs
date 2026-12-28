# Owned Chatter rollouts

Evaluations run through Harbor, which uses `run_attempt` and the graders here.
The durable queue and its CLI came first and are kept as a tested, model-free
example of recovery and cancellation.

Trusted local integration for the existing screenshot-only and browser-code agents.
The CLI and durable queue support one synthetic `post-v1` scenario with scripted
providers and make no model API calls. Trusted Python callers can supply an
`external_agent(url, artifacts)` callback in `AttemptOptions` for paid agents or
[Harbor trials](../../evals/chatter-README.md). The callback must stop its agent
resources before returning and write `artifacts/summary.json`; callback errors
leave cleanup unconfirmed and preserve the database for operator recovery.
Harbor must stop its separate agent before releasing this callback, even if the
owned execution deadline expires. This is not a calibrated benchmark; see the
[matched Luna smoke report](../../evals/reports/chatter-luna-comparison.md).

## How an attempt is built

`run_attempt(AttemptOptions(...))` in `attempt.py` sets up a world, runs the
agent and always finishes in this order: stop everything that can write, save
the final state, grade it, delete the world.

| Module | What it owns |
| --- | --- |
| `options.py` | The settings of one attempt, checked before anything is created |
| `receipt.py` | `attempt.json` and the states an attempt moves through |
| `processes.py` | Starting, recording and stopping the attempt's processes |
| `database.py` | The attempt's PostgreSQL container and the world inside it |
| `attempt.py` | The order of the steps, and when the database must be kept |

An attempt moves from `setup` to `execution` to `verification` to `terminal`. A
failed setup skips `execution`, but no state can skip the cleanup.

## Boundary

- Each attempt has a fresh artifact ID, private PostgreSQL container/database, authenticated app endpoint and agent execution process group. No development database, server or browser session is attached.
- `attempt.json` records creation intent before provisioning. Browser-code owns a fresh Docker Sandbox microVM; `code-sandbox.json` records its name, immutable UUID, pinned kit, worker image and lifecycle. `code-resources.json` records inner code-container intent/IDs. Cleanup and recovery use the sandbox UUID; names alone are never deletion permission.
- The app reuses `chatter.ui.create_ui_app` and its database lifespan. A server-side credential fixes the actor to Ana, as in the development proxy. Credentials stay in trusted process environments and the owned database container configuration, not artifacts or workers.
- Both modes use the same canonical seed, Ana (`U0000ANA`), `#general` (`C0000GEN`) and exact text `Owned synthetic rollout message.` Separate repeatable-read SQL snapshots grade one new top-level message, unchanged existing messages and unchanged other tables. The actor's consumed empty channel-draft row/revision is the one permitted operational change. Plain rich-text blocks must match the intended text.
- Agent execution is stopped and its code sandbox is removed, then the app is drained/stopped, before final SQL verification. Unresolved sandbox cleanup leaves the grade unknown. Forced/uncertain app termination leaves grade unknown. Evidence precedes database removal. Primary outcome, nullable grade/usage/cost, evidence errors and cleanup errors remain separate.
- Once baseline capture is attempted or execution begins, Postgres is retained unless writes are confirmed stopped and `final-state.json` was durably saved. Failed cleanup records the retained container ID (or intended name) and reason. Recovery never deletes such a world when the final snapshot is missing or invalid; after confirming writes stopped, an operator must durably save the SQL snapshot as `final-state.json` and reconcile explicitly. Recovery checks that this file is a JSON object, not that its contents match the world. Earlier setup failures can still be cleaned up. Retained containers use resources and may contain diagnostic data.
- Setup, execution, verification and cleanup have independent deadlines. Cancellation signals the owned process group, then escalates and verifies its disappearance. Container cleanup checks immutable identities. Unknown creation outcomes or mismatched identities require operator attention, not wildcard deletion.

### Code-mode connection graph

```text
trusted host provider ── browser-code loop ── sbx exec stdio ── worker
                                                            [inside microVM]
                                                                    │ HTTP
                                                      assigned loopback gateway
                                                                    │ bounded stdio
                                                        trusted host HTTP relay
                                                                    │ one fixed origin
                                                          owned Chatter app
                                                                    │ SQL
                                                          owned private Postgres
```

Every browser-code attempt uses a mountless Docker Sandbox microVM with its own
Docker daemon, 2 CPUs, 2 GiB memory and scoped deny-all egress. The trusted host
loads the immutable local code image into that daemon; all worker/gateway/capture
Docker commands go through `sbx exec`. PostgreSQL, the Chatter app, the provider,
and evidence remain on the host side. No API key or app/database credential is
passed into the microVM. Concurrent code attempts each need their own VM memory.

Inside the microVM, the gateway and worker share a `--network none` network namespace. The gateway runs fixed trusted code in a different PID/filesystem namespace and user. Only its stdio transport reaches the host relay; the worker gets no database, provider or admin credentials. The relay does not accept target URLs, follow redirects, forward Authorization, or expose CONNECT/WebSocket tunnels.

The original container audit, read-only roots, capability/seccomp restrictions, cgroup limits, absence of host mounts/Docker sockets, loopback-only interfaces, absent routes and VSOCK denial remain enforced. A trusted bridge canary and peer prove that a sibling listener is healthy before the actual worker tests denial of Postgres, that listener, host services, metadata and public internet. These probes run before model-controlled code.

The outer boundary is now a Docker Sandbox microVM with a separate kernel. The inner worker/gateway/capture separation remains container-based and shares that VM kernel. Use a patched trusted `sbx` runtime and reviewed local images. The disposable browser identity grants access only to its assigned world, but browser code can inspect its own browser/session state. Confinement does **not** enforce UI-only behavior: direct same-app HTTP is possible. The fixed demonstration source is reviewed separately as UI-only; grade is independent of protocol compliance. Visual remains screenshot/action-only; code retains Python Playwright/DOM access.

## Run

Use the workspace environment with `chatter-rollout` and `harness[browser]` installed. For a new development environment: `uv sync --all-packages --all-extras`, then install the matching Python Playwright Chromium. Do not replace an environment another owner is using. The implementation checks used the existing environment and installed only this editable package with `uv pip install --offline --no-deps -e packages/chatter-rollout`.

Browser-code additionally requires standalone **`sbx` v0.51.0** (tested), Docker sign-in, and an operator-initialized global network policy. See [installation](https://docs.docker.com/ai/sandboxes/install/). The runtime never changes the global policy: each new sandbox has its own deny-all rule, skills disabled, no static MCP servers, and no host workspace mounts. Its shell kit is pinned in `harness/sandbox.py`; initial kit provisioning may download through the sandbox manager.

The worker Dockerfile extends the reviewed, locally cached harness worker image by immutable digest and adds only the trusted gateway. Neither the build nor attempts need a model key. Worker images must already be local: the host streams the pinned image into the sandbox's isolated daemon and verifies its ID rather than pulling a mutable tag. New standalone code attempts have a 300-second outer execution budget (visual: 50 seconds); queued code attempts also use 300 seconds (queued visual: 120 seconds).

```sh
mkdir -p .local/chatter-rollout
BUILD="$(mktemp -d "$PWD/.local/chatter-rollout/frontend.XXXXXX")"
apps/chatter-web/node_modules/.bin/vite build apps/chatter-web --outDir "$BUILD"
docker build --pull=false --network none --provenance=false \
  -t chatter-rollout-worker:local packages/chatter-rollout/worker
CODE_IMAGE="$(docker image inspect chatter-rollout-worker:local --format '{{.Id}}')"
# Exact already-local PostgreSQL 18 image used in verification (Linux/arm64):
PG_IMAGE=sha256:3a4264520e121176619f54ff867d12774bc81e95e7b84db58d63bccdb6144b81

uv run --no-sync python -m chatter_rollout --root .local/chatter-rollout/owned-attempts \
  attempt --postgres-image "$PG_IMAGE" --frontend "$BUILD" --mode visual
uv run --no-sync python -m chatter_rollout --root .local/chatter-rollout/owned-attempts \
  attempt --postgres-image "$PG_IMAGE" --frontend "$BUILD" --mode browser_code \
  --code-image "$CODE_IMAGE"
```

A fresh UUID directory is allocated each time. Do not share a standalone attempt root with a queue root. Standalone invocation returns nonzero for agent/control errors, failed/unknown grade or failed cleanup. See `attempt.json` and `agent/summary.json`, not just the exit status.

## Durable local batches

Create a JSON configuration with `scenario`, `modes`, `repeats`, immutable `postgres_image`/`code_image` IDs and an absolute `frontend` directory:

```json
{
  "scenario": "post-v1",
  "modes": ["visual", "browser_code"],
  "repeats": 2,
  "postgres_image": "sha256:REPLACE_WITH_64_HEX_DIGITS",
  "code_image": "sha256:REPLACE_WITH_64_HEX_DIGITS",
  "frontend": "/absolute/path/to/owned/frontend"
}
```

```sh
uv run --no-sync python -m chatter_rollout --root /tmp/OWNED_QUEUE submit config.json
uv run --no-sync python -m chatter_rollout --root /tmp/OWNED_QUEUE run --slots 2
uv run --no-sync python -m chatter_rollout --root /tmp/OWNED_QUEUE status
uv run --no-sync python -m chatter_rollout --root /tmp/OWNED_QUEUE cancel ATTEMPT_ID
uv run --no-sync python -m chatter_rollout --root /tmp/OWNED_QUEUE retry TERMINAL_ATTEMPT_ID
mkdir -p /tmp/NEW_EXPORT
uv run --no-sync python -m chatter_rollout --root /tmp/OWNED_QUEUE export \
  --metadata /tmp/NEW_EXPORT/attempts.jsonl --archive /tmp/NEW_EXPORT/artifacts.tar.gz
```

SQLite contains metadata only. Each operation uses its own bounded-contention connection. `BEGIN IMMEDIATE`, conditional claim updates, explicit commit/rollback and fresh claim tokens protect ownership. The claim commits before execution starts; no browser/model operation holds a queue transaction. Updates require the current attempt ID/token. Submitted configuration cannot contain extra credential/provider options; this version intentionally supports only the fixed scripted provider and canonical seed.

A POSIX file lock permits one supervisor per queue/runtime root. SIGINT/SIGTERM stop active execution with bounded cleanup. Queued cancellation commits before a row can be claimed. For active cancel/finish races, a cancellation request committed before the terminal transaction wins; a terminal commit first rejects later cancellation. Cancellation is terminal only after writes stop and cleanup completes.

After supervisor loss, `run` reconciles recorded process start times/commands, exact container identities and creation journals before it claims new work. It stops old execution and records `interrupted`; it never resumes/replays a partial world. `retry` creates a new ID/world and predecessor link. Existing evidence is retained; stopping an orphan may append terminal trajectory records.

`needs_attention` blocks claims and retries across the entire root. After resolving a known cleanup problem, explicitly run `reconcile ATTEMPT_ID`; it takes the supervisor lock and rechecks identities before releasing that barrier. Unresolved creation or mismatched identity remains blocked. There is no wildcard janitor or automatic stale-timestamp takeover.

Exports omit ownership tokens, validate regular files using no-follow directory traversal, reject symlinks/special files/traversal and known/textual credentials, and enforce a byte budget. `manifest.json` reports missing/omitted artifacts. PNG pixels are not scanned: use synthetic secret-free pages only. Exports must be outside the runtime root and cannot overwrite existing files.

## Verification and limits

See [Docker Sandboxes migration verification](../harness/reports/docker-sandboxes.md) for current sandbox checks. [The earlier verification report](reports/verification.md) records the previous container-only backend, receipts and unrelated failed checks. Queue/process tests use synchronization barriers or observed readiness markers, not elapsed sleeps as race evidence.

```sh
CHATTER_ROLLOUT_POSTGRES_IMAGE="$PG_IMAGE" \
CHATTER_ROLLOUT_CODE_IMAGE="$CODE_IMAGE" \
CHATTER_ROLLOUT_FRONTEND="$BUILD" \
uv run --no-sync pytest packages/chatter-rollout/tests -q
```

Without these opt-in variables, resource tests **skip**; that is not a lifecycle/isolation pass. Local POSIX execution and the tested Linux Docker engine are required. No distributed scheduler, dashboard, MCP adapter, cloud deployment, arbitrary tasks or paid-provider queue options are included.

Implementation references: [SQLite transactions](https://www.sqlite.org/lang_transaction.html), [RETURNING is not a commit](https://www.sqlite.org/lang_returning.html#acid_changes), and [asyncio cancellation/cleanup](https://docs.python.org/3/library/asyncio-task.html#task-cancellation).

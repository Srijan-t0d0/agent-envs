# Isolated browser-code attempts

`harness.browser_code.run_browser_code` is separate from the screenshot-only
`harness.visual.run_visual`. It uses the same `Provider.complete(messages, tools)`
seam and OpenRouter **Chat Completions**, not Responses or computer-use tools.
MCP behavior and the visual action allowlist are unchanged.

The default runtime and CLI support only the owned, anonymous `synthetic-form`
fixture. They do not accept arbitrary URLs, development worlds or existing browser
sessions. No development server, database, port configuration or existing browser
is attached, reset or dropped.

A trusted caller can supply an explicit `CodeContainer` runtime whose target and
immutable image must match the invocation. Its `start_app()` hook provisions the
owned loopback endpoint; `start()` still enforces the original container and
kernel audits before code execution. `checkpoint()` runs only after worker
removal. These hooks do not add a URL flag, host networking or a sandbox fallback.
The separate [Chatter rollout package](../../chatter-rollout/README.md) uses a
network-none stdio gateway and external SQL verifier for disposable authenticated
Chatter worlds. Its own receipts, not the synthetic-form demonstration below,
provide Chatter integration evidence.

## Build and run

Requirements: Python 3.12+, the workspace's existing `uv` environment, a local
Docker engine with the pinned worker image, and standalone **Docker Sandboxes
`sbx` v0.51.0** (tested on Apple Silicon macOS). Complete `sbx login` and initialize
its global network policy once as an operator. The runtime does not change that
policy; it creates every attempt with an additional scoped deny-all rule.
The old `docker sandbox` command is not supported. See the official
[installation instructions](https://docs.docker.com/ai/sandboxes/install/).

Each attempt creates a mountless microVM using the pinned shell kit in
`harness/sandbox.py`, with 2 CPUs and 2 GiB memory, skills off and no static MCP
servers. Its Docker daemon is separate from the host engine. The trusted host
streams `docker image save` into `sbx exec -i ... docker image load`, verifies the
image ID, then starts the inner worker/app containers through `sbx exec`.
No image registry or workspace mount is needed for that transfer. Initial shell
kit provisioning can require network access by the sandbox manager; sandbox
egress remains denied. The code runner needs no host Playwright installation;
the visual comparison does. The runner does not switch host Docker contexts.

From the repository root:

```sh
docker build -t harness-browser-code:c4b packages/harness/browser_worker
IMAGE="$(docker image inspect harness-browser-code:c4b --format '{{.Id}}')"
```

The Dockerfile pins Python's base digest and Playwright 1.58.0/its Chromium build.
Its build context excludes everything except the Dockerfile and two worker
sources. Build-time package downloads occur during trusted setup, not during
model execution. No key, `.env`, workspace or credential is supplied to the build.
The runner requires the immutable `sha256:…` ID, never the mutable tag.

For the offline paired smoke test, install the declared browser extra and its
matching host Chromium if not already installed:

```sh
uv sync --all-packages --extra browser
uv run --no-sync playwright install chromium
uv run --no-sync python packages/harness/examples/browser_pair_demo.py \
  /tmp/browser-pair-new --image "$IMAGE"
```

The output directory must not exist. The example uses scripted responses and
makes **no model API requests**. It runs the same task/seed/anonymous identity on
separate fresh instances of the same fixture: one owned host fixture for visual,
one owned container fixture for browser-code. It independently checks persisted
submissions and reconstructs every browser-code model input. Its source uses UI
locators only. See [`../examples/browser-pair/pair-summary.json`](../examples/browser-pair/pair-summary.json)
for a saved run and the two attempt directories for trajectories and PNGs.

The saved example is a plumbing check, **not a model benchmark**. Visual used
macOS Chromium 145.0.7632.6; browser-code used Linux Chromium 145.0.7632.0. The
recorded counts are four visual decisions versus three browser-code decisions
(two code executions). Actual browser-operation counts are **unavailable**, not
inferred from Python source. Both grades and API costs remain null.

### Paid attempt: explicit operator gate

Before invoking a paid model, verify an **open-weight** model's current image and
function-tool support, provider availability/routing and current input/output
prices. Give the user an estimate for the proposed decision/image/token budget
and obtain approval. `--cost-approved` records operator intent; it does **not**
perform that research or obtain approval itself. No paid call was made for this
implementation. Never use a closed-weight paid fallback.

```sh
# OPENROUTER_API_KEY stays only in the trusted runner's environment.
uv run --no-sync python -m harness.browser_code_cli task.txt \
  --fixture synthetic-form --image "$IMAGE" \
  --artifacts /tmp/browser-code-new --model VERIFIED_OPEN_WEIGHT_MODEL \
  --only VERIFIED_PROVIDER --cost-approved
```

Provider responses may still fail capability checks at runtime. There is no
worker-action replay on failure. Exit status describes attempt control flow,
not task success: `finish` and decision exhaustion do not certify a grade.

## Isolation boundary

Each attempt owns one Docker Sandbox microVM and creates uniquely named, labeled
containers **inside its isolated Docker daemon**, never published ports:

- **App, UID 1001:** `--network none`; its loopback-only fixture writes state in
  its private `/work` tmpfs. There is no HTTP state/admin endpoint.
- **Worker, UID 1000:** shares only that app's network namespace, not its PID or
  filesystem namespace. Arbitrary Python executes **only here**. Persistent
  globals, `page` and `await observe()` last for this attempt. Top-level await,
  Playwright DOM reads/locators and multiple browser operations per block work.
- **Trusted final observer, UID 1002:** launched only after the worker is forcibly
  removed. The runner independently reads the app's bounded state file and opens
  a fresh browser to capture the persisted fixture. This is **not** a copy of the
  worker's live DOM, cookies or local storage. These are fixture-specific
  checkpoints, not an atomic PNG/state pair or a generic asynchronous-world
  quiescence protocol.

Every container has a read-only root, all capabilities dropped,
`no-new-privileges`, 1 CPU, 768 MiB memory including swap, 256 PIDs, 64 MiB shared
memory, bounded 128 MiB `/tmp` and `/work` tmpfs mounts, and no Docker log storage.
There are no host mounts, Docker sockets, host devices, host PID/network modes or
provider/database/admin credentials. An environment-name allowlist rejects
ambient Docker-client proxy configuration or unexpected image environment
variables; the inherited public base-image `GPG_KEY` is explicitly emptied.

The trusted runner checks Docker configuration, Linux engine identity and actual
kernel state before exposing code execution: effective capabilities zero,
seccomp filtering, no-new-privileges, loopback as the only UP interface, no IPv4
routes, AF_VSOCK unavailable/denied, and actual cgroup-v2 memory/swap/PID/CPU
settings (not merely Docker configuration fields). Some kernels list DOWN tunnel devices;
these provide no route and cannot be enabled without network-administration
capabilities. If Docker, the image, kernel checks or confinement fail, the attempt
ends `isolation_error` with code execution disabled. There is **no host-process,
host-network or import-filter fallback**.

`--network none` confines IPv4/IPv6 traffic outside Python. The assigned loopback
app is reachable; public services, cloud metadata, host services, sibling worlds
and another controlled container listener are not. Tests first prove the latter
listener is healthy from a trusted bridge peer, then prove worker denial.

The outer Docker Sandbox is a per-attempt microVM with a separate Linux kernel.
The inner worker, app, and capture containers share that microVM kernel; their
separation is still a container boundary. Use a patched trusted sandbox runtime
and reviewed images. Image provenance remains an operator responsibility.
The Chatter adapter keeps its app, database, credentials, and authoritative SQL
grading outside the microVM and reaches only its assigned app via a bounded
host-side stdio relay. It does not attach to a background development world.

`Sandbox.start()` audits empty host/runtime mounts, the pinned kit, VM sizing,
and scoped deny-all policy before image transfer or model execution. Every
transport operation checks the sandbox UUID from `sbx ls`; changed identities
fail closed. Cleanup removes only that recorded sandbox, verifies disappearance,
and reports unresolved creation or deletion rather than falling back to host
execution. Rollout journals allow crash recovery; old container-only receipts
retain a cleanup-only compatibility path. The standalone loop relies on bounded
finalization and cannot guarantee cleanup after SIGKILL or machine failure.
See [current migration checks](../reports/docker-sandboxes.md); saved examples
and earlier verification tables describe the previous container-only backend.

### Network isolation does not enforce UI-only behavior

Python can call the assigned app's ordinary HTTP endpoints directly, including
through `urllib` or Playwright's request APIs. Removing a ready-made HTTP helper,
checking imports or inspecting ASTs cannot prevent this. The fixture's public
submission endpoint is necessarily reachable.

Browser-code runs therefore start with `compliance: "unreviewed"` and `grade:
null`. Independently inspect the recorded source, outputs and state before any
benchmark grade. If a run bypasses the declared UI protocol, externally label it
**noncompliant/invalid**, even when the final submission is correct. Do not turn
`finish`, a worker claim or a matching final-state string into passing evidence.
The paired example's separate trusted review labels its known scripted source;
it does not classify arbitrary model programs. Direct HTTP in security tests is
an adversarial probe, not a compliant task trajectory.

## Bounds, protocol and evidence

Defaults: 30 decisions, 120 seconds for attempt work, 30 seconds per provider
call and 10 seconds per code execution. Sandbox creation and image loading are
included in that attempt deadline, with a 120-second startup cap. Trusted callers
can increase the overall attempt timeout; Chatter allows 240 seconds inside its
300-second outer execution phase. A cold start that exceeds a deadline fails
closed rather than running on the host.
Cleanup/final capture have their own bounded grace windows. One decision may
request exactly one `execute_browser_code(code)` or `finish()`; every rejected
choice consumes a decision. Multiple calls execute **none**, receive matching
rejections and can recover. Missing/duplicate/unrepresentable IDs terminate the
protocol. Model-written Python is never compiled, imported, evaluated or run in
a host subprocess.

Limits checked outside the worker include 64 KiB source, 16 KiB each stdout,
stderr and exception text, two viewport PNGs per block, 4 MiB per PNG, 12 MiB IPC,
512 KiB assistant decisions, and 64 MiB total evidence with 8 MiB reserved for
terminal evidence. Fixture state has a 1 MiB serialized UTF-8 quota, 100 entries,
4,000 characters each, 32 KiB request bodies and bounded connection waits.
Invalid Unicode cannot poison the trusted capture path.

The host allocates artifact basenames and accepts only validated base64 PNGs:
exact viewport, CRCs, bounded pixel decompression and no ancillary compressed
profiles/text. There is no archive extraction, container-file copy or worker
selected host path. PNGs can still be forged by arbitrary Python: structural
validation is not proof of screenshot provenance.

Normal stdout/stderr, exceptions and partial observations become bounded tool
results. Best-effort worker checks detect pending tasks, unconsumed child-task
failures, delayed timers, threads and children; unclean results terminate the
worker. These checks can be evaded/monkeypatched and are **not** isolation.
Trusted deadlines, raw-stream guards and container destruction are authoritative.
Docker's stdout/stderr channels can race; a returned worker frame does not
override a later independently detected raw-stream limit. A raw stderr flood
triggers an external kill and is retained in terminal metadata.

Every JSONL record is tagged `agent_mode: "browser_code"`. Decision records include
submitted source, its SHA-256, a redaction flag, call/results, input observation
IDs, execution status, elapsed time and provider-call metadata. Observation rows
identify **untrusted worker** versus **trusted outside-worker capture**. Initial
and final IDs, effective image/runtime/limits, model/provider/routing, token and
cost data when actually supplied, errors and cleanup faults appear in summary.
Unavailable telemetry is null, never invented. Secrets and data URLs are removed
from JSONL; PNGs are private files and are not general-purpose redacted imagery.
Source URL literals are retained for protocol audit unless credential-bearing;
known environment secrets are redacted even in quoted source. Redacted source is
explicitly marked, and its original hash is not an executable replay artifact.

`harness.evidence.reconstruct_input(path, decision)` reconstructs both modes using
ordered observations, matching tool results and next-input references. It returns
messages and tool schema; text is the sanitized durable version, so redacted
content cannot be recovered. Per-block `code_redacted` flags identify source
changes. It does not rerun Python or browser actions.

Completed/partial evidence and a pending terminal summary are saved first. The
worker is then removed, independent fixture state/capture are saved, and only
owned app/observer resources are removed. Final records include cleanup results;
cleanup errors do not erase the primary failure. Timeout, worker death,
cancellation and unknown outcomes never replay a block. Browser exceptions remain
visible; an unclean browser also takes the fatal background-work path. Cancellation
shields finalization, including a second cancellation during capture.

For a normal stop use Ctrl-C or SIGTERM on the runner. SIGKILL, machine loss or a
Docker-daemon outage cannot guarantee cleanup. In that case inspect only this
attempt's label/name and remove **those IDs**, never all containers or a shared
world:

```sh
docker ps -a --filter label=harness.attempt=c4b-EXACT_SUFFIX
# Inspect the returned IDs/labels first, then:
docker rm --force EXACT_OWNED_IDS
```

The default fixture prefix uses `c4b-…` and is recorded as `attempt_id` in the initial
JSONL metadata and summary, and in container names/labels. Trusted runtimes may
supply their own persisted attempt prefix. Cleanup checks the exact name, attempt
label, image and confirmed creation ID before removing a container. Uncertain or
mismatched identities remain cleanup errors rather than deletion authority. There is no global janitor or generic world manager.

## Verification

```sh
HARNESS_BROWSER_CODE_IMAGE="$IMAGE" uv run --no-sync pytest packages/harness/tests -q
uv run --no-sync ruff check packages/harness
uv run --no-sync ruff format --check packages/harness
uv run --no-sync mypy packages/harness/src packages/harness/tests packages/harness/browser_worker packages/harness/examples
uv run --no-sync ty check packages/harness
```

Verified on Docker Desktop 4.86.0 / Linux Docker Engine 29.7.2, Apple Silicon,
using image
`sha256:aa208fc8af9b4c8d7edd49bf04eb32ceb48500d2d852ffc965b7c4720dedb22e`.
At that implementation check, the image's worker/fixture source hashes matched
the working files. Explanatory comments were added afterward without changing
executable tokens or Python ASTs. Rebuild the image to include the annotated
sources; saved example evidence remains the original, unmodified run.

| Check | Result |
| --- | --- |
| Harness suite, Docker opted in | **191 passed** within the full repository run |
| Harness Ruff / format / mypy / ty | **All passed**; 28 formatted files, 26 mypy source files |
| Paired scripted fixture | **Both independent state checks passed**; reconstruction matched every code decision |
| Full repository pytest | **781 passed, 3 failed**, 17 warnings |
| Repository Ruff / mypy / ty | 8 / 153 / 27 existing diagnostics, all in untouched Chatter files |
| Repository format / `git diff --check` | **Passed** |
| Owned attempt containers after verification | **None remain** |

The three unrelated failures remain
`packages/chatter/tests/test_compose_drafts.py::test_compose_lifecycle_send_and_rollback`,
`packages/chatter/tests/test_drafts.py::test_draft_lifecycle_and_races` (expanded
response fields), and
`packages/chatter/tests/test_ui.py::test_existing_api_behavior` (26 methods versus
an expected 23). No Chatter files were changed to make these checks pass.

Without `HARNESS_BROWSER_CODE_IMAGE`, Docker integration cases explicitly skip;
that is not an isolation verification. Tests cover actual socket denial, assigned
app access, no host secrets/mounts/privilege, fresh browser/global/filesystem state,
malformed/duplicate calls, exception recovery, image/output bombs, quota/Unicode,
worker/browser death, infinite loops, background work, cancellation, uncertain
submissions without replay, process-tree canaries, forged claims, final evidence
and resource removal. The paired demo also checks exact evidence reconstruction.

## Architecture references and licenses

Reviewed OpenAI's [architecture notes](https://github.com/openai/openai-cua-sample-app/blob/6dd34b40acc1d002696ccd41aaf0a1f2f2be290c/python-app/docs/architecture.md)
and [Responses loop](https://github.com/openai/openai-cua-sample-app/blob/6dd34b40acc1d002696ccd41aaf0a1f2f2be290c/python-app/app/responses_loop.py)
at revision `6dd34b40acc1d002696ccd41aaf0a1f2f2be290c`, and checked the pinned and
current-main [MIT license](https://github.com/openai/openai-cua-sample-app/blob/6dd34b40acc1d002696ccd41aaf0a1f2f2be290c/LICENSE)
(Copyright 2025 OpenAI). This implementation borrows architectural ideas, not
source code. It deliberately retains this repository's Chat Completions provider
and concrete evidence/cleanup conventions; no upstream Responses adapter,
PyAutoGUI loop or separate orchestration framework was imported.

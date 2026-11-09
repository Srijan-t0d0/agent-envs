# Chatter rollout verification

## Scope and ownership

The integration is in `packages/chatter-rollout`, with explicit workspace dependencies. Existing provider loops, visual permissions, browser-code permissions and evidence helpers are reused. The current source—not the earlier synthetic-form demonstration—was used to identify the integration seams.

Owner approval was obtained before changing shared world/container APIs. Existing uncommitted harness/provider work was preserved. No staging, commits, pushes, paid model calls, dashboard, MCP adapter, deployment or distributed scheduling was performed. Teaching files were not changed.

### Changed paths

- New package: `packages/chatter-rollout/{pyproject.toml,README.md,src/chatter_rollout/,worker/,tests/,reports/}`.
- World seam: `packages/chatter/src/chatter/world.py`, `packages/chatter/tests/test_world.py`. `fresh_world(database=..., prune_templates=False)` permits durable predeclared identities without deleting shared templates; defaults are unchanged.
- Generic container seams and safe cleanup: `packages/harness/src/harness/{browser_code.py,code_container.py}` and `packages/harness/tests/{test_browser_code.py,test_code_container.py}`. Trusted runtime hooks retain loopback URL validation, image matching and OS/container audits. Cleanup now checks name/label/image/creation ID rather than deleting uncertain names.
- Documentation: `packages/harness/README.md`, `packages/harness/browser_worker/README.md`.
- Workspace/test discovery: `pyproject.toml`, `uv.lock`; `.gitignore` excludes only this change's local evidence directory. Existing harness dependency/lock changes were retained, not attributed to this integration.

## Owned attempts

All paths below are relative to the repository root. The standalone attempts use the same seed, actor, channel and exact scenario text on separate worlds.

| Mode | Attempt ID | Agent stop | Independent SQL grade | Cleanup |
|---|---|---|---|---|
| Visual | `680d0e3a9b4d498094ecfad2e71a18f5` | `done` | true | complete, no residual |
| Browser-code | `b4aa438ff35c420f8a788187227f2a0b` | `finish` | true | complete, no residual |

Receipts: `.local/chatter-rollout/owned-attempts/ATTEMPT_ID/attempt.json`; SQL snapshots and `agent/` trajectories/images are in the same attempt directory. `.local/chatter-rollout/owned-{visual,code}.json` contain command results.

Visual used macOS Chromium **145.0.7632.6**; code used Linux Chromium **145.0.7632.0**, both Python Playwright **1.58.0**, 1280×720. Scripted provider usage and cost are null, not zero. `finish`/`done` did not supply the grade. The parent receipt records a separate review of fixed UI-only script source; the generic code summary correctly remains `compliance: unreviewed`.

The code receipt includes kernel/cgroup auditing and these actual worker probes:

- Assigned loopback UI: HTTP 200.
- Owned Postgres `172.17.0.3:5432`: denied, `ENETUNREACH`.
- Healthy bridge canary `172.17.0.4:8081`: denied, `ENETUNREACH`; a separate trusted peer first proved it reachable.
- Host bridge gateway `172.17.0.1:54924`, metadata `169.254.169.254:80`, public `1.1.1.1:443`: denied, `ENETUNREACH`.

The worker had only loopback UP, no external route, denied VSOCK, no effective capabilities, seccomp/no-new-privileges, and the original resource/mount restrictions. These probes complement—not replace—the OS-enforced boundary. The connection graph is documented in the package README.

## Four attempts, two slots

Exported verification job: `f26d2fd126f14c648956cf099df08e9b`.

Queue root: `.local/chatter-rollout/pytest-final-3/test_four_attempts_are_indepen0`.

| Attempt | Mode | State |
|---|---|---|
| `52d35dead5f74fd390fccb189327ceb8` | visual, repeat 0 | succeeded |
| `dec960b44845435daa07c6478205ed57` | visual, repeat 1 | succeeded |
| `d69a428da42749d2a98d0a33d60e128a` | browser-code, repeat 0 | succeeded |
| `1307d47f5f7d4666b56d86eb91b7625a` | browser-code, repeat 1 | succeeded |

All four have identical SQL baselines, distinct database/container/endpoint identities, one correct final message each and no cross-attempt additions. An independent synchronized supervisor test checks the slot ceiling. A second real four-attempt hold job proves that persisted cancellation requests reach two active execution slots, then the next two, without duplicate execution.

Offline queue tests include a two-process claim race, independent post-claim write access, stale-token rejection, cancel-before-claim and event-ordered cancel/finish races. Cancellation committed before terminal update wins; terminal commit first rejects later cancellation. Unknown cleanup blocks claims and retry until explicit successful reconciliation.

## Cancellation, restart and cleanup receipts

Under `.local/chatter-rollout/pytest-final-3/`:

- `test_active_cancellation_waits0/655fa19ae7dd46ada9d9bded9c0283ab/attempt.json`: visual cancellation, writes stopped, cleanup complete.
- `test_active_cancellation_waits1/4310309d22a24942abb12f598ecbf390/attempt.json`: code cancellation, writes stopped, cleanup complete.
- `test_queue_cancellation_reache0/`: persisted queue cancellation across both slots and both modes. Each result is cancelled only after owned execution stops and cleanup completes.

Supervisor SIGKILL/restart cases, each with grade null, `interrupted`, writes stopped and no residual resources:

| Phase/mode | Recovery receipt |
|---|---|
| Setup/visual | `test_restart_recovers_owned_re0/artifacts/8e0418dd488d42caa091082a74b3cb3f/recovery.json` |
| Setup/code | `test_restart_recovers_owned_re1/artifacts/c4cd482edcfd45ac91fcf581b7023645/recovery.json` |
| Execution/visual | `test_restart_recovers_owned_re2/artifacts/51a478e4625e4eafa13e9927aa7d1b63/recovery.json` |
| Execution/code | `test_restart_recovers_owned_re3/artifacts/77a2987ea0be4b7fbf85e66de04cc58c/recovery.json` |

The tests synchronize on persisted setup/execution readiness, kill only the supervisor, prove exclusive-lock rejection before that kill, then restart and verify physical resources are stopped/removed. Baseline bytes and existing trajectory prefixes survive; shutdown can append terminal evidence. No partial world is replayed.

Injected cleanup failures retain primary completion and grade true while naming the exact PostgreSQL residual. Separate `remedial-cleanup.json` files prove identity-checked removal; the original failed receipts are unchanged:

- `test_cleanup_failure_preserves0/2de64d8c533f434184fc23c27a9fb680/`.
- `test_cleanup_failure_preserves1/07a7a064a9e0465fac7a3a1bbd28ed4f/`.

The final resource audit is `.local/chatter-rollout/final-resource-audit.json`: no owned Postgres or rollout code containers remain. Tests also verify existing caller containers and a caller-owned HTTP server survive. No caller browser profile/session was used.

## Export

```sh
.venv/bin/python -m chatter_rollout \
  --root .local/chatter-rollout/pytest-final-3/test_four_attempts_are_indepen0 export \
  --metadata .local/chatter-rollout/final-batch.jsonl \
  --archive .local/chatter-rollout/final-batch.tar.gz
```

Result: `missing: []`, `omitted: []`; archive approximately 3.4 MiB, below the 256 MiB cap. Export tests round-trip metadata/configuration/result/image relationships and reject traversal, symlinks, special files, credential keys/values and oversized output. They use actual `Queue.rows()` records as well as adversarial fixtures. Ownership tokens are excluded. An additional actual-batch round trip (`.venv/bin/python .local/chatter-rollout/verify_export.py`) preserved all four attempt/mode/config/result relationships and reconstructed all **16 decisions** identically with `harness.evidence.reconstruct_input`. Its receipt is `.local/chatter-rollout/export-roundtrip.json`; uncompressed contents total 3,752,312 bytes. PNG secret scanning is deliberately not claimed.

## Reproducible checks

Tested with local Linux Docker Engine **29.7.2** on Docker Desktop/macOS arm64. The immutable images were:

```sh
PG_IMAGE=sha256:3a4264520e121176619f54ff867d12774bc81e95e7b84db58d63bccdb6144b81
CODE_IMAGE=sha256:ed64422770125bb6a1756b916797a353df632a8075a55d1154914730bba4ca3d
BASE_IMAGE=sha256:aa208fc8af9b4c8d7edd49bf04eb32ceb48500d2d852ffc965b7c4720dedb22e
BUILD="$PWD/.local/chatter-rollout/frontend"
```

The README has fresh-output build and attempt commands. The final new-package check was (the retained receipt examples above are from the preceding successful `pytest-final-3` run):

```sh
CHATTER_ROLLOUT_POSTGRES_IMAGE="$PG_IMAGE" \
CHATTER_ROLLOUT_CODE_IMAGE="$CODE_IMAGE" CHATTER_ROLLOUT_FRONTEND="$BUILD" \
.venv/bin/pytest packages/chatter-rollout/tests -q \
  --basetemp=.local/chatter-rollout/pytest-final-4 --tb=short
```

**Do not reuse that saved basetemp path**: pytest deletes an existing basetemp. Choose a fresh suffix when reproducing so prior evidence survives.

| Command | Observed result |
|---|---|
| New package suite, Docker/browser opted in | **123 passed**, 96.93 seconds |
| `HARNESS_BROWSER_CODE_IMAGE="$BASE_IMAGE" .venv/bin/pytest packages/harness/tests -q --tb=short` | **196 passed**, 114.03 seconds |
| Scoped Ruff, including both packages and changed world/test files | Passed |
| Scoped Ruff format check | Passed, 51 files |
| Scoped strict mypy for harness source/tests/worker/examples and rollout source/tests | Passed, 44 files |
| `.venv/bin/ty check packages/harness packages/chatter-rollout` | Passed |
| `uv lock --offline --check`; `git diff --check` | Passed |

## Failed or incomplete repository checks

These are **not passes** and were not repaired by changing another owner's work.

- Full repository Python suite on a separately owned PostgreSQL container: **911 passed, 3 failed**, 17 warnings, 240.84 seconds. Failures are unchanged Chatter expectations: `test_compose_lifecycle_send_and_rollback` and `test_draft_lifecycle_and_races` expect older draft fields; `test_existing_api_behavior` expects 23 methods rather than 26. The exact driver is `.local/chatter-rollout/verify_repository.py python`; log and cleanup receipt are in `.local/chatter-rollout/verify-python-97e4fa4a508148e4bb0c45d1a4965d9e/`. The subsequently added real queue-cancellation test passed separately and in the final 123-test suite.
- Repository Ruff: **8 errors** in untouched Chatter files. Repository mypy: **153 errors in 7 untouched files**. Repository ty: **27 diagnostics**, all outside the changed integration. Logs: `.local/chatter-rollout/repository-{ruff,mypy,ty}.log`.
- `npm --prefix apps/chatter-web run typecheck`: failed on the unchanged unused `Unavailable` import in `src/ThreadView.tsx`.
- Full frontend browser suite: **incomplete** at its 260-second watchdog, reaching case 92/133 with 40 reported failures. Examples are old `toHaveValue` assertions against the current contenteditable editor and older draft-row shapes. It used a disposable source snapshot, private Postgres, fresh ports and owned browser contexts—not caller development services. Evidence: `.local/chatter-rollout/verify-frontend-4eeef33b566b40b782ee35a90f5257b9/`. Its detached owned Vite group outlived the test runner; `frontend-remediation.json` records exact snapshot-path/group-member verification and removal. `resource-check.json` proves the private Postgres was removed and caller containers preserved. No full frontend PASS is claimed.

Earlier failed readiness and overly strict trajectory-equality checks remain in local evidence. The final tests permit append-only terminal evidence, not replacement of prior trajectory data.

## Known limits

This is a local POSIX/Docker implementation with one fixed scripted scenario. Submitted frontend build paths must remain under the caller's control and unchanged for a batch. No model quality, cost calibration, arbitrary-task support, general image DLP, Windows portability or kernel-exploit resistance is claimed. Unknown resource creation and mismatched process/container identity intentionally stop recovery for operator attention. The full repository/frontend acceptance gates remain red/incomplete as recorded above; scoped integration success does not turn them green.

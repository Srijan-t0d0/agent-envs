# Custom rollout queue/supervisor — scripted live operational check

## Result

**Eight live-resource tests passed. Post-run audit: passed with evidence/telemetry warnings on interrupted agents.**

This run exercised the actual custom SQLite `Queue`, `run_queue()` supervisor, scripted executor subprocesses and resource recovery. It did **not** use Harbor to orchestrate these attempts.

Across eight private queue roots: **16 attempts, 8 visual and 8 browser-code**:

- 6 `succeeded`, independently regraded true from saved SQL snapshots.
- 6 intentionally `cancelled`, SQL grade false because the scripted task had not posted.
- 4 `interrupted` after killing the supervisor; aggregate grade remains unknown (`null`).

All 16 queue results confirm stopped writes and completed owned resource cleanup. Final inventory: **zero `chatter.rollout` containers and zero sandboxes**. All 42 recorded executor/app/database subprocess identities were absent; the killed supervisors were also waited for by the tests. No paid model calls and no production source edits.

## What ran

### Existing opt-in resource suite: six tests

`packages/chatter-rollout/tests/test_supervisor.py`:

| Test | Coverage |
| --- | --- |
| `test_four_attempts_are_independent` | Four jobs, two execution slots, both modes; unique databases/ports/container identities, matching canonical baselines, independent SQL success and cleanup |
| `test_queue_cancellation_reaches_two_owned_slots` | Four held attempts across two waves; cancellation requested through `Queue.request_cancel`; both modes reach cancelled/stopped/cleaned state |
| `test_restart_recovers_owned_resources[setup-visual]` | Kill the owned supervisor with SIGKILL during setup, restart, recover and mark interrupted |
| `test_restart_recovers_owned_resources[setup-browser_code]` | Same setup interruption path for code-mode configuration; execution/Sandbox startup has not yet happened |
| `test_restart_recovers_owned_resources[execution-visual]` | Kill supervisor during active held executor; restart stops writes but retains protected world for explicit final snapshot/reconciliation |
| `test_restart_recovers_owned_resources[execution-browser_code]` | Same execution interruption and protected-world recovery with a real Sandbox worker |

**6 passed in 141.25 seconds; none skipped.** The restart tests also check supervisor-lock exclusion, preserved baseline/trajectory evidence, no surviving owned process groups, and no duplicate attempt row.

### Additional peer-survival checks: two tests

Local fixture `test_peer_survival.py::test_cancel_one_peer_completes`, parameterized over visual and browser-code.

Each test submits two real jobs to the custom queue, runs two slots, cancels A through the queue and verifies B survives A's cleanup before completing successfully.

A controlled scheduling barrier uses SIGSTOP on **only B's freshly spawned, identity-checked executor process group**. This holds B deterministically while A reaches its provider wait. After A cancellation:

- A is `cancelled`, writes stopped, owned resources removed.
- B remains `running`, with no cancel request.
- B's executor identity remains present and its world remains exactly unchanged.
- B has no premature final snapshot.
- SIGCONT resumes B; it executes the normal scripted UI task and becomes `succeeded`, independently regraded true.

Finally logic resumes a paused owned executor before draining on failure. This is a controlled executor scheduling test, not a demonstration that both peers were actively producing browser actions simultaneously.

**2 passed in 76.29 seconds.**

## Recovery is deliberately conservative

The execution-phase crash tests do not claim that restart can reconstruct all final state automatically. They explicitly verify this sequence:

1. Restart discovers the interrupted owner and stops the remaining executor/resources.
2. Missing final-state evidence causes `needs_attention`; PostgreSQL stays retained.
3. The trusted test helper captures the retained world after writes stop.
4. Explicit recovery/reconciliation completes cleanup and records `interrupted` with unknown grade.

The supervisor does not silently rerun the task or label it successful. Setup-phase interruptions, before the protected baseline exists, can clean up directly. A full machine crash or loss of local journals was not tested.

## Warning discovered by the independent audit

The resource tests passed, but raw agent summaries are not warning-free:

- Four interrupted/cancelled visual summaries report context `TargetClosedError` and failed final capture with `TargetClosedError`.
- Four interrupted/cancelled browser-code summaries report failed final capture with `IsolationError`; their agent cleanup error lists are empty.
- The six successful summaries have no such errors.

The custom stop path signals the executor process group, which can terminate browser/transport children before the agent's final close/capture hooks finish. This is consistent with the observed warnings. The audit separately confirmed owned processes and containers were gone, and SQL state was available for cancellation grading or explicit crash reconciliation. **No resource leak was observed.**

The aggregate cancellation/recovery receipts report completed resource cleanup but do not carry these late agent-summary warnings into aggregate evidence fields. Raw summaries and exports preserve them. Treat this as a diagnostic aggregation gap: **complete resource cleanup is not the same as complete final screenshot evidence**. A follow-up should preserve these distinctions rather than silently ignoring all close/capture exceptions or treating a known already-closed context as an unproven resource leak.

The first post-run audit intentionally rejected a blanket “all agent cleanup/evidence errors empty” condition. Inspection identified the interruption-specific warnings above; the completed audit records them explicitly as `passed_with_warnings`. No production behavior or passing-test assertions were weakened to hide a runtime failure.

## Evidence and audit

Root: `.local/chatter-operational-custom-20261111-1447/`.

- `run.log`, `junit.xml`: existing six real-resource tests.
- `peer-run.log`, `peer-junit.xml`: additional two peer-survival tests.
- `test_peer_survival.py`, `peer-source.json`: exact additional fixture and source hash.
- `pytest/`, `peer-pytest/`: all private queue databases, receipts, SQL snapshots, screenshots, trajectories and recovery journals. Pytest's `*current` symlinks alias existing directories; the audit deduplicates resolved roots rather than double-counting them.
- `provenance.json`: initial image/resource inventory, HEAD and 61 relevant source/test/frontend/dependency hashes; all hashes checked unchanged after live execution. The working tree remains dirty, not an immutable-commit benchmark.
- `audit_custom.py`, `audit.json`: independent saved-SQL regrading, queue/result states, interruption warnings, source hashes, final resource and process-identity checks.
- `exports/`: eight bounded queue metadata/trajectory archives. Exports completed without unsafe-reference rejection; manifests have no missing references. Readiness-marker files are intentionally omitted. Archive member paths were checked without extracting. PNG content is not secret-scanned; pages are the owned synthetic benchmark.

Frontend reused `.local/chatter-comparison/frontend`. Images:

- PostgreSQL: `sha256:3a4264520e121176619f54ff867d12774bc81e95e7b84db58d63bccdb6144b81`.
- Worker/gateway: `sha256:ed64422770125bb6a1756b916797a353df632a8075a55d1154914730bba4ca3d`.

The two test runs took approximately 218 seconds combined, excluding preparation and independent audit. API keys were unset and no env file was loaded. The native custom executor uses `ScriptedProvider`/`HeldProvider`, not a model provider.

## Reproduction

Use a **fresh** ignored operational root. Pytest `--basetemp` may delete existing contents; never point it at this completed run or caller-owned data.

```sh
env -u OPENAI_API_KEY -u OPENROUTER_API_KEY -u ANTHROPIC_API_KEY \
  PYTHONDONTWRITEBYTECODE=1 \
  CHATTER_ROLLOUT_POSTGRES_IMAGE=sha256:3a4264520e121176619f54ff867d12774bc81e95e7b84db58d63bccdb6144b81 \
  CHATTER_ROLLOUT_CODE_IMAGE=sha256:ed64422770125bb6a1756b916797a353df632a8075a55d1154914730bba4ca3d \
  CHATTER_ROLLOUT_FRONTEND="$PWD/.local/chatter-comparison/frontend" \
  .venv/bin/python -m pytest -p no:cacheprovider \
  packages/chatter-rollout/tests/test_supervisor.py::test_four_attempts_are_independent \
  packages/chatter-rollout/tests/test_supervisor.py::test_queue_cancellation_reaches_two_owned_slots \
  packages/chatter-rollout/tests/test_supervisor.py::test_restart_recovers_owned_resources \
  --basetemp=.local/chatter-operational-<fresh-id>/pytest -vv
```

The peer fixture is local and derives repository root from its location two directories below the repo. Copy it to a fresh `.local/chatter-operational-<fresh-id>/` before repeating with the same image/frontend variables and a separate fresh `--basetemp`.

## Limits and conclusion

The custom path now has live evidence for concurrent fresh attempts, queue cancellation, surviving peers, exclusive supervisor ownership, setup/execution supervisor death, conservative recovery and bounded export. This closes more than the prior Harbor normal-cancellation smoke, but is still a small operational matrix.

Not covered here: statistical load/reliability, more than two execution slots, whole-host failure, cancellation during an in-flight write/code block, corrupted/lost journals, remote/distributed environments, exhaustive timeout/setup/fault-injection matrices, paid-provider evaluation or complete feature parity with Harbor.

**Conclusion:** the core custom orchestration paths worked in these real checks. Preserve the diagnostic warning gap as a follow-up; do not describe this as warning-free or proof that the custom runner supports everything Harbor does.

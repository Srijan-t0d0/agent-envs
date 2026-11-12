# Chatter Harbor concurrency and cancellation — scripted live check

## Result

**PASS: four paired checks, eight real Harbor trials.** Six trials completed the task with independent SQL grade true and Harbor reward 1. Two trials were intentionally cancelled, recorded `CancelledError`, ran no Harbor verifier, and left the application unchanged. All eight owned lifecycles completed cleanup.

Run: 2026-11-11, approximately 14:34–14:36 local (09:04:18–09:05:58 UTC), about 101 seconds for the live matrix. This is a bounded operational check, not a reliability or load benchmark.

| Mode | Paired check | Outcome |
| --- | --- | --- |
| Visual | Two overlapping trials; A posts and finishes while B is held | Both reward 1; A's message absent from B; A cleanup leaves B intact |
| Visual | Cancel A with both browsers running; B then completes | A cancelled and cleaned; B unchanged, then reward 1 |
| Browser code | Two overlapping trials in separate Sandbox microVMs | Both reward 1; separate worlds/ports/sandboxes; A cleanup leaves B intact |
| Browser code | Cancel A with both Sandbox workers running; B then completes | A cancelled and removed; B world/Sandbox survives and earns reward 1 |

## Method

- Used actual `Trial.create(config).run()`, the existing `ChatterEnvironment`, the Chatter post task, real PostgreSQL containers/apps, Playwright browsers and Sandbox microVMs.
- A dedicated local `BaseAgent` fixture reused `BrowserAgent.setup` and the actual `run_visual` / `run_browser_code` loops. Only decision-making was replaced by `ScriptedProvider`. No patching/mocking of world, runtime, SQL grading or cleanup.
- The fixture is not the paid adapter's `run()` implementation: no model/provider client was constructed. API keys were unset for the command; no `.env` was loaded and no paid model calls were made.
- Both attempts reached a barrier inside their first provider call before either could act. This establishes overlap of the real browser/runtime phases, rather than merely scheduling two tasks that run sequentially.
- Asserted unique PostgreSQL container IDs, database names and app ports; code mode additionally asserted distinct, live Sandbox names.
- Both initial SQL snapshots exactly matched the canonical baseline.
- In success pairs, allowed only A to act, checked its SQL grade true before finish, and checked B remained exactly unchanged. After A's cleanup, checked B again before allowing B to finish.
- In cancellation pairs, called `cancel()` on A's actual Harbor trial task while its agent loop waited at the first-decision barrier. Waited for normal Harbor cancellation/finalization. Checked no application changes, cancelled agent summary, no Harbor reward, stopped execution and complete cleanup. Then inspected B's still-live SQL state/Sandbox before letting B finish.
- While agents were held, asserted no final snapshot or completed grade existed. Successful Harbor verification-start events occurred after agent-end events. A post-run audit also confirmed all eight owned final SQL snapshot timestamps were later than agent-end events.
- Recomputed all eight SQL grades from saved baseline/final snapshots after the run. Six true, two false (the cancelled trials posted nothing).
- Cancellation is separate from SQL grading: the cancelled trials have an owned final SQL grade false, but Harbor records cancellation and does not invoke its verifier.

## Resources and evidence

Pinned PostgreSQL image:
`sha256:3a4264520e121176619f54ff867d12774bc81e95e7b84db58d63bccdb6144b81`

Pinned worker/gateway image:
`sha256:ed64422770125bb6a1756b916797a353df632a8075a55d1154914730bba4ca3d`

Frontend reused `.local/chatter-comparison/frontend`, not a newly rebuilt UI. Browser-code fresh final capture remained disabled. This operational fixture used longer episode/provider budgets for deliberate barriers; its timings are not comparable with the paid smoke timings.

Evidence root: `.local/chatter-operational-20261111-1426/`.

- `operational_check.py`: exact local scripted test fixture with assertions; syntax and Ruff checks passed before execution.
- `summary.json`: top-level passed result.
- `audit.json`: independently checked per-attempt outcomes, SQL grades, cleanup, agent/verifier ordering and process checks.
- `events.jsonl`, `run.log`: barriers, SQL checkpoints, cancellation and Harbor lifecycle events with timestamps.
- `provenance.json`: HEAD, dirty status and SHA-256 hashes for 65 relevant source/task/frontend files, including this test script. All 65 hashes were checked unchanged after the run. This is still a dirty-tree run, not an immutable-commit claim.
- `worlds/<id>/`: owned receipts, baseline/final SQL snapshots, copied agent evidence and code journals.
- `trials/chatter-<mode>-<id>/`: actual Harbor configs/results and browser screenshots/trajectories.
- Top-level checkpoint JSON files preserve trusted intermediate SQL observations without connection credentials.

| Case | A | B |
| --- | --- | --- |
| Visual success | `95ce5874b8664120976883bf47f105c4` | `a7d4f01e3af54809aa23d650c00002a5` |
| Visual cancellation | `9aafd9e9b19f4da6b17a7b58110b1be6` (cancelled) | `3c2f8df0b67842b3be02678d35eef36a` |
| Code success | `f1f62625867e45f3bb8bcbe60a93c20a` | `e4480bd460d24027bfa406283b834175` |
| Code cancellation | `5eaf583f0e044bb8a1592721cb3efd11` (cancelled) | `28d1a315f1ff4d16ab47af731fbf888a` |

Cleanup was checked per attempt by exact ownership label and Sandbox name. The final live inventory showed **zero `chatter.rollout`-labelled containers and zero sandboxes**. All 16 recorded app/database subprocess identities were absent. No broad resource deletion, prune or caller-owned resource cleanup was used.

No production Python or task source was changed to make the checks pass. Added this report, the ignored local test/evidence, and a narrow `.gitignore` rule for operational artifact directories.

## Reproduction

The fixture deliberately refuses reuse of its artifact root (`run.lock` and exclusive directories). Preserve this completed run. For a new run, copy the fixture to a fresh `.local/chatter-operational-<new-id>/` directory first; `ROOT` derives from its location. Run from the repository root using the project virtualenv, without an env file:

```sh
env -u OPENAI_API_KEY -u OPENROUTER_API_KEY -u ANTHROPIC_API_KEY \
  PYTHONDONTWRITEBYTECODE=1 .venv/bin/python \
  .local/chatter-operational-<new-id>/operational_check.py
```

The fixed local images, existing frontend build, Docker and configured `sbx` runtime must exist. The command creates eight fresh disposable worlds and four Sandbox microVMs, with at most two trials/microVMs at once. Inspect receipts on failure; never rewrite ownership identities to force deletion.

## Limits

- One paired check per case, concurrency two; not a statistical reliability or scheduler load test.
- Actual Harbor trial task cancellation, not a subprocess SIGTERM/CLI-control test or forced host kill/restart.
- Cancellation occurred with real runtimes active but paused before their first action. Did not cancel during in-flight worker code, a write, startup, teardown or an intentionally failed stop.
- No new forced-host-kill recovery, uncertainty-retention fault injection, custom SQLite queue exercise, remote backend or larger batch.
- Successful checks establish the tested ownership, state separation and normal cancellation paths; they do not prove general UI-only code compliance or complete confinement against arbitrary hostile code.

## Next

These bounded concurrency and normal-cancellation checks are now complete. Preserve/commit source provenance and proceed to Chatter MCP/access-mode work. Add crash/in-flight-failure acceptance before unattended or high-volume evaluation; do not treat this small matrix as full operational certification.

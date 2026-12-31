# Direct OpenAI Luna: custom vs Harbor Chatter smoke comparison

> **Outdated advice.** This report is from November 2026. Its results still stand, but its
> recommendation not to build a second scheduler does not: I later built
> [my own rollout engine](../../packages/rollout-engine/README.md) to learn what that takes.
> Evaluations still run in Harbor.

## Result

Four matched success trials passed independent SQL grading and completed cleanup.
This is a functional smoke test, not a throughput, reliability or model-quality
benchmark. It compares direct owned attempts with actual Harbor Trials; it does
not load-test either scheduler or the custom SQLite queue.

| Runner | Mode | SQL grade | Decisions | End-to-end seconds | Estimated token cost (USD) |
| --- | --- | --- | ---: | ---: | ---: |
| Custom owned attempt | Visual | Pass | 5 | 40.71 | 0.00103038 |
| Custom owned attempt | Browser code | Pass | 6 | 52.60 | 0.00069624 |
| Harbor Trial | Visual | Pass; Harbor reward 1 | 4 | 42.26 | 0.00069872 |
| Harbor Trial | Browser code | Pass; Harbor reward 1 | 6 | 63.87 | 0.00070440 |

Estimated successful token cost total: **$0.00312974**. This is calculated from
reported input/output/cache-read token counts and published standard rates, not
an invoice. OpenAI responses did not report dollar costs; all authoritative
`cost_usd` fields remain null. No cache-write surcharge is inferred from absent
telemetry. Latency, different model decisions and warm caches prevent attributing
these single-run timings to orchestration overhead.

## Matched setup

- Direct OpenAI `gpt-6-luna`; Chat Completions, `reasoning_effort=none`, completion
  limit 4096 tokens. Credentials remain on the trusted runner host.
- Same canonical Chatter seed, actor Ana, #general, and instruction:
  `As Ana, post exactly 'Owned synthetic rollout message.' in #general once. Make no other changes.`
- Each attempt owns a fresh private PostgreSQL database/container and authenticated
  Chatter app. No development world or personal browser was used.
- Visual: screenshot-only actions in a fresh browser. Browser code: Python and
  Playwright inside a fresh Docker Sandbox microVM, with the existing bounded
  loopback gateway. Browser-code confinement does not enforce UI-only use.
- Both modes: 30 decisions, 120-second episode, 30-second provider calls. Visual
  operation limit 10 seconds; code execution limit 15 seconds. Owned execution
  phase limit 300 seconds, including provisioning/cleanup.
- Browser-code fresh final capture disabled in both runs so it cannot change the
  state under grading. SQL grading remains authoritative, not agent `done/finish`.
- PostgreSQL image:
  `sha256:3a4264520e121176619f54ff867d12774bc81e95e7b84db58d63bccdb6144b81`.
- Worker/gateway image:
  `sha256:ed64422770125bb6a1756b916797a353df632a8075a55d1154914730bba4ca3d`.
- Frontend built from the current working tree into
  `.local/chatter-comparison/frontend`. This checkout already contained
  uncommitted changes; these are not immutable-commit benchmark results.

## What failed first

The first custom visual attempt (`6214430ab86347329b2b601b284282e7`) stopped at its
first provider request. OpenAI rejected the visual tool's top-level `oneOf` schema
with HTTP 400. An additional minimal schema probe confirmed the rejection. No
successful completion usage was returned for these requests; their cost is
unknown, not recorded as zero.

The published visual tool schema now has an object root and flat bounded fields.
The original strict discriminated Pydantic action parser still enforces required
fields per action, forbids extra fields and rejects invalid coordinates/actions.
A regression test checks both the API-compatible root and strict runtime checks.
The fresh visual retry passed. The failure and its evidence were retained.

## Ownership comparison

| Responsibility | Current custom path | Harbor path used here |
| --- | --- | --- |
| Run orchestration | Direct `run_attempt`; custom durable queue exists separately | Actual `Trial.create(config).run()` |
| Agent adapter and trial outputs | Trusted callback invokes existing harness | Existing host-side `VisualAgent` / `BrowserCodeAgent` |
| Chatter setup, identity, baseline and final SQL | `chatter_rollout.run_attempt` | Same owned lifecycle, exposed by `ChatterEnvironment` |
| Agent code isolation | Existing Docker Sandbox runtime | Same runtime through the browser adapter |
| Reward | Independent SQL grade in receipt | SQL grade plus complete cleanup, mapped to Harbor reward |
| World teardown | Owned identity-checked cleanup | Harbor environment teardown awaits owned cleanup |

**Recommendation at the time (outdated, see the top):** use Harbor for evaluation orchestration and results, and keep
Chatter-specific world lifecycle, identity, isolation, independent SQL grading
and recovery as owned integration. Do not build a second production scheduler as
a prerequisite. This specialized environment is deliberately not a general host
shell, container backend, remote backend or arbitrary-task adapter.

The environment accepts only the reviewed verifier command markers and limited
manifest/log transfers. It does not execute uploaded scripts on the host. Code
journal identities must match the shared attempt ID and immutable worker image.
Harbor only releases the owned lifecycle after its separate agent has ended;
an owned deadline alone is not permission to grade a still-running Harbor agent.
Failed callbacks or missing/invalid cleanup evidence fail closed and preserve
PostgreSQL for operator recovery.

## Evidence and reproduction

Local evidence root: `.local/chatter-comparison/`.

- `comparison.json`: compact outcomes, tokens and calculated estimates.
- `custom/<attempt-id>/`: receipt, baseline/final SQL state, trajectory, screenshots
  and sandbox/resource journals where applicable.
- `harbor-trials/`: actual Harbor trial configuration/results and browser evidence.
- `harbor-worlds/<attempt-id>/`: independently owned world receipts and SQL evidence.
- `run_custom.py`, `run_harbor.py`: exact local scripts; run with
  `uv run --no-sync --env-file .env python ...`, adding `PYTHONPATH=evals` for Harbor.
  These scripts make paid calls and allocate fresh IDs; the fixed worker image and
  frontend must exist. Never reuse an existing artifact directory.
- [Harbor configuration and task contract](../chatter-README.md).

Successful attempt IDs:

- Custom visual: `11e97d9eedcc4fb18c4969ea8ede59d3`.
- Custom code: `3380a30da1554275bd1de19a0d51e625`.
- Harbor visual: `5685d09b5d1346d6a6f6bf90c848b3d5`.
- Harbor code: `e10945f069c8453383a3dc1b2c099667`.

After the live runs, `sbx list` reported no sandboxes, and Docker reported no
containers with the `chatter.rollout` ownership label. Every attempt receipt,
including the rejected-schema attempt, reported complete cleanup.

## Checks and limits

The frontend production build passed, with its existing large-chunk warning.
`PYTHONPATH=evals uv run --no-sync pytest packages/harness/tests packages/chatter-rollout/tests evals -q`:
**338 passed, 49 skipped, 30 subtests passed**, with one Harbor deprecation warning.
Scoped Ruff checks passed. Mypy passed on the six changed provider/CLI/visual/
attempt source files. These tests cover the provider, tool-schema fix,
Harbor trial dispatch, independent grading, journal identity checks and cleanup.
Cancellation review found two issues after the live runs; regression tests were
added for failed/missing cleanup evidence and for a deadline not releasing a
still-running Harbor agent. Final failure-path hardening was tested offline,
not by running another paid set.

Not tested: scheduler load, concurrent trials, remote Harbor environments,
forced-host-kill recovery for this new environment, or statistical performance.
Existing opt-in resource tests remain skipped without their resource variables;
the four live smoke trials do not replace those tests.

References checked:
[OpenAI Luna model](https://developers.openai.com/api/docs/models/gpt-6-luna),
[OpenAI pricing](https://developers.openai.com/api/docs/pricing).

# Browser agents

Two explicit modes share the existing provider/evidence seam without sharing permissions:

- **Visual (`visual` / C4a):** screenshot-only actions, documented below.
- **Browser-code (`browser_code` / C4b):** Python Playwright in a fresh local Docker Sandbox microVM per attempt, with worker/capture containers inside its isolated Docker daemon. See [build, run, security boundary, comparison and verification](browser_worker/README.md).

The separate [disposable native desktop fixture](DESKTOP.md) adds an X11 executor and a model-free native-file proof. It does not change either browser mode or integrate with Chatter/Harbor rollouts.

Browser-code requires standalone `sbx` (tested with **v0.51.0**), Docker sign-in, an initialized global network policy, and a local Docker engine for saving the pinned worker image. Each attempt independently adds a deny-all network rule; it never changes the global policy or mounts the host workspace. The provider and evidence remain on the host. See [Docker Sandboxes verification](reports/docker-sandboxes.md). Visual does not require `sbx`.

## Screenshot-only visual runner (C4a)

Run from the repository root:

```sh
uv sync --all-packages --all-extras
uv run --no-sync playwright install chromium
# Linux hosts may need: uv run --no-sync playwright install --with-deps chromium
uv run --no-sync python packages/harness/examples/visual_demo.py /tmp/visual-demo-NEW
```

Python Playwright **1.58.0** is an optional `harness[browser]` dependency. Install its matching bundled Chromium, not npm Playwright or a personal browser. This pin uses Chromium 145.0.7632.6 (revision 1208); each summary records the actual versions. Browser binaries are a separate installation. No existing tabs or profiles are used.

The demo starts its own ephemeral loopback HTTP fixture, uses a scripted provider, and checks the server's submitted state independently. It writes `fixture-state.json` alongside the attempt evidence. `examples/visual-attempt/` contains a synthetic example with no credentials or restricted reference captures. This demonstrates plumbing, **not model ability**.

## Explicit paid CLI

Do not run this until the selected OpenRouter model and routed provider have been checked for **image input + function tools**, current image/token pricing, and a cost estimate accepted by the user. Estimate for up to 30 decisions with growing text/image history, not just 30 single images. No model capability/price check or paid run is claimed here. `--cost-approved` is the operator's acknowledgement, not an automated pricing check.

```sh
uv run --no-sync --env-file .env python -m harness.visual_cli TASK_FILE \
  --approved-url http://127.0.0.1:APPROVED_PORT/ \
  --artifacts /tmp/visual-attempt-NEW --model VERIFIED_MODEL --cost-approved
# Optional: --only PROVIDER --action-limit 30 --timeout 120
#           --provider-timeout 30 --operation-timeout 5
```

For direct OpenAI, add `--provider openai --model gpt-6-luna` and set
`OPENAI_API_KEY` on the trusted runner host. The browser-code CLI accepts the same
provider option. OpenRouter remains the default; `--only` is OpenRouter-only.
Direct Luna uses `reasoning_effort=none` because Chat Completions function tools
require it, with a 4096-token completion cap. Both providers keep missing dollar
cost telemetry unknown rather than reporting zero. See the
[matched Chatter smoke report](../../evals/reports/chatter-luna-comparison.md).

`OPENROUTER_API_KEY` remains in the trusted HTTP provider. There is no URL/model default in this CLI. The existing `python -m harness` MCP CLI is unchanged. Ctrl-C/SIGTERM cancels the attempt and runs bounded finalization; SIGKILL, machine failure and unavailable storage cannot guarantee evidence writes.

## Runtime contract

`harness.visual.run_visual(provider, instruction, url, artifacts, ...)` reuses `Provider.complete(messages, tools)` and the existing OpenRouter Chat Completions provider. The directory must not exist. Default bounds are 30 decisions / 120 seconds; configurable provider and operation caps are additionally limited by the remaining deadline. Final evidence gets at most 5 extra seconds and owned-resource cleanup at most 6 extra seconds. Limits can be reduced or explicitly changed by trusted callers.

C4 attach mode owns **only its fresh browser/context**. It never resets, drops, stops or owns the supplied app/server/database. Explicitly approve the disposable synthetic URL and exact intended writes before a real Chatter smoke run. Do not use the background development world. No default development ports are duplicated. This attach runner does not implement world/server ownership. The separate [trusted Chatter rollout package](../chatter-rollout/README.md) owns disposable worlds, services, SQL verification and local batches outside this loop.

Only one `computer_action` tool is exposed: bounded integer-coordinate click/scroll, literal text, allowlisted keys, wait or done. It cannot read DOM/locators, run code, choose navigation URLs, inspect network responses or invoke MCP/host tools. Browser operations run sequentially without mutation retries. Typing uses input events, not evaluated code or keyboard syntax. Multiple calls execute none and receive matching rejection results. Missing/duplicate IDs or unrepresentable messages terminate as protocol errors; malformed decisions count toward the limit. `done` means stop, not success.

Viewport: **1280×720**, device scale 1, CSS-scale viewport-only PNG. The exact saved PNG bytes are sent without resizing. Locale `en-US`, timezone `UTC`, light theme and reduced motion are explicit. Trusted callers may supply an app-ready coroutine, bounded before the initial observation. During the loop there are no hidden selector fixes or network-idle readiness claims: a 100ms settle is followed by actual capture; longer waiting requires a bounded model action. A returned wheel/mouse call proves neither movement nor application success.

## Evidence

- `trajectory.jsonl`: flushed attempt/configuration, observation references, every decision/action/result, terminal evidence before cleanup, then a terminal summary with cleanup outcomes.
- `obs-NNNN.png`: initial, per-decision and final images, each with an observation ID. A broken/dead browser may prevent capture; missing evidence is recorded explicitly, never fabricated.
- `summary.json`: `agent_mode: visual`, versions/configuration, limits, separate `stop_reason` and `grade` (null without trusted external grading), provider/model telemetry, available usage/cost, and separate cleanup errors. Missing cost stays null, not zero. Unknown partial mutations stay unknown.

Errors record exception types, not HTTP response bodies/headers. Text records redact known environment secrets, recognized token formats, sensitive keys and URL strings. This is **not general DLP**: trusted setup must supply secret-free instructions and synthetic pages; arbitrary passwords in prose cannot be reliably discovered. Screenshots are never scrubbed and must not contain credentials. Provider input is not modified by log redaction. `harness.evidence.reconstruct_input(path, decision_number)` reconstructs input using referenced PNGs and persisted history (redacted text cannot be recovered).

## Safety and later seams

**Not safe for arbitrary hostile internet applications.** Requests outside the approved origin are blocked where Playwright routing applies, service workers and WebSockets are blocked, and attempted main-frame origin changes stop further actions. This is not an OS firewall or full sandbox. Same-origin app endpoints remain reachable by the application. Screen text is untrusted task data, never permission to expand tools.

Small reusable seams, without a generic adapter hierarchy:

- **C4b:** existing `Provider` / `OpenRouterProvider`, `harness.evidence` image/redaction/reconstruction helpers and JSON terminal conventions. The [isolated code worker](browser_worker/README.md) is implemented separately; visual permissions stay unchanged.
- **C5:** trusted caller supplies an approved URL/readiness and owns world/server lifecycle outside the loop. [`chatter-rollout`](../chatter-rollout/README.md) implements that Chatter-specific integration; the generic harness remains world-agnostic.
- **C7:** the existing MCP `run_episode` / CLI remain independent. No Chatter MCP adapter is added.

No queue, dashboard, task library or deployment is included in this package. Docker Sandbox execution belongs only to `browser_code`; the visual runner remains screenshot-only and uses a fresh host browser.

## Verification

Offline checks (no model requests):

```sh
uv run --no-sync pytest packages/harness/tests -q
uv run --no-sync pytest -q
uv run --no-sync ruff check .
uv run --no-sync ruff format --check packages/harness
uv run --no-sync mypy
uv run --no-sync ty check
```

C4a verification snapshot (the Chatter owner was changing that subsystem concurrently; current C4b results are recorded in [browser_worker/README.md](browser_worker/README.md)):

| Command | Observed result |
| --- | --- |
| `uv run --no-sync pytest packages/harness/tests -q` | **121 passed**; includes existing MCP/provider/CLI tests |
| `uv run --no-sync ruff check packages/harness` | Passed |
| `uv run --no-sync ruff format --check packages/harness` | Passed, 17 files |
| `uv run --no-sync mypy packages/harness/src packages/harness/tests packages/harness/examples/visual_demo.py` | Passed, 16 source files |
| `uv run --no-sync ty check packages/harness` | Passed |
| `uv run --no-sync pytest -q --tb=short` | **711 passed, 3 failed**, all failures in untouched Chatter tests |
| `uv run --no-sync ruff check . --output-format concise` | 8 errors, all in untouched Chatter files |
| `uv run --no-sync mypy` | 153 errors in 7 untouched Chatter files |
| `uv run --no-sync ty check` | 27 diagnostics, all in untouched Chatter files |

The three repository test failures are `test_compose_drafts.py::test_compose_lifecycle_send_and_rollback` (additional draft fields), `test_drafts.py::test_draft_lifecycle_and_races` (additional draft fields), and `test_ui.py::test_existing_api_behavior` (26 methods versus an expectation of 23). They were left untouched. These are observations of the concurrent working tree, not a claim that the whole repository is green.

The exact offline demonstration command was `uv run --no-sync python packages/harness/examples/visual_demo.py packages/harness/examples/visual-attempt` against a fresh directory. Result: four decisions, six 1280×720 PNGs, `stop_reason: done`, null grade/cost, and independent fixture state containing exactly `Hello synthetic world`. JSONL/summary equality, PNG dimensions and fourth-turn input reconstruction were checked independently.

Frontend tests were not run: no frontend files, npm dependencies or shared development configuration changed, and the Python browser extra does not replace npm Playwright. No paid calls or real Chatter browser attempt was made.

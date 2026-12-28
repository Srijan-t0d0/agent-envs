# Harbor agents

- `harness_agent:HarnessAgent`: existing CaseOps MCP agent.
- `browser_agent:VisualAgent`: screenshots and bounded mouse/keyboard actions.
- `browser_agent:BrowserCodeAgent`: Python/Playwright in a Docker Sandbox microVM.
- `desktop_agent:DesktopAgent`: mouse and keyboard on an XFCE desktop. It works only
  with `desktop_environment:DesktopEnvironment`; see [Desktop tasks](#desktop-tasks).

The browser adapters are host-side agents. They reuse the existing model loops;
Harbor owns trial scheduling, task services, timeouts, teardown and reward
verification. They do not start Chatter or use the custom rollout queue.

## Browser task contract

A trusted task must start its disposable UI **before agent setup**, expose it to
the Harbor runner host, and publish `/tmp/browser-task.json` in Harbor's agent
environment:

```json
{"url": "http://127.0.0.1:49152/"}
```

This is the only manifest field. The adapter downloads it with Harbor's file API;
the task image does not need Python, pip or Playwright. The manifest is limited to
4096 characters. URLs must use HTTP, numeric IPv4 loopback, an explicit nonzero
port, and the root path, without credentials, query parameters or fragments.

**The port is on the runner host, not the task container.** Task infrastructure
must arrange the port publication or tunnel; the adapter does not discover Docker
addresses or create tunnels. Each concurrent trial needs its own fresh world and
unique loopback port. A remote Harbor backend needs a trusted tunnel to the
runner host. The task owns that tunnel's cleanup too.

Use only reviewed benchmark tasks. The manifest grants access to a host loopback
service; URL validation cannot prove service ownership. Never point it at a
personal browser, an existing development world, or an admin endpoint. The
existing CaseOps MCP tasks do not implement this browser contract.

Keep the task verifier outside the agent interface. It must independently inspect
the final application state and write Harbor's reward. `done`, `finish`, and a
decision limit end an attempt; none asserts a passing grade. Match task, seed and
browser identity across the two modes when comparing them.

### Supported web applications

Both modes are confined to one origin. Browser-code reuses the existing bounded
HTTP-to-stdio gateway: GET/POST, up to 64 KiB per request and 2 MiB per response.
It forwards Content-Type and a rewritten same-origin Origin header, not arbitrary
headers. It does not relay cookies, Authorization, Location, WebSockets, SSE or
cross-origin assets. It also does not maintain a relay-side cookie session.
Serve a self-contained, anonymous UI, or give each trial a disposable identity in
a trusted task-side proxy. Cookie-based login and other HTTP methods need gateway
work before they can be evaluated with both modes.

Code can inspect DOM and use Python. Isolation does **not** prove UI-only
compliance: code can also request same-app endpoints. The task interface must not
expose verifier/admin/database operations. Visual mode stays screenshot-only.
Neither adapter accepts MCP tools.

## Host preparation

```sh
uv sync --all-packages --extra browser
uv run --no-sync playwright install chromium
```

Code mode also needs Docker and the configured `sbx` runtime described in the
[worker setup](../packages/harness/browser_worker/README.md). Build a local worker
and add the same small gateway used by Chatter (the image contains no Chatter app):

```sh
docker build -t harness-browser-code:local packages/harness/browser_worker
BASE_IMAGE="$(docker image inspect harness-browser-code:local --format '{{.Id}}')"
docker build --build-arg BASE="$BASE_IMAGE" -t harness-browser-gateway:local \
  packages/chatter-rollout/worker
IMAGE="$(docker image inspect harness-browser-gateway:local --format '{{.Id}}')"
```

Pass the immutable `sha256:...` image ID, not a tag. Isolation/image audit failure
stops execution; there is no host-code or plain-container fallback.

## Run

First verify the model's image/tool capabilities and current pricing, estimate the
cost, and obtain approval. `cost_approved=true` records that approval; it does not
check capabilities or impose a dollar cap. Keep `OPENROUTER_API_KEY` on the runner
host, for example in `.env`. Agent environment options are consumed on the host,
not injected into task commands or the worker.

For a task directory that implements the contract:

```sh
PYTHONPATH=evals uv run --env-file .env harbor run \
  -p "$TASK" -a browser_agent:VisualAgent -m "$MODEL" \
  --ak cost_approved=true --ak only="$PROVIDER" --ak action_limit=30

PYTHONPATH=evals uv run --env-file .env harbor run \
  -p "$TASK" -a browser_agent:BrowserCodeAgent -m "$MODEL" \
  --ak cost_approved=true --ak only="$PROVIDER" --ak image="$IMAGE" \
  --ak action_limit=30 --ak timeout=300
```

For direct OpenAI, use `-m gpt-6-luna --ak provider=openai` and set
`OPENAI_API_KEY` on the runner host; omit `--ak only`. OpenRouter remains the
default. Direct Luna runs without reasoning for Chat Completions tool support.
The trusted [Chatter post task](chatter-README.md) now implements this contract
with owned worlds and independent SQL grading. See the
[actual four-way smoke results](reports/chatter-luna-comparison.md).

Set the task's `[agent].timeout_sec` above the episode timeout, with time left for
sandbox provisioning and bounded cleanup. Common agent options are `only`,
`action_limit` (30), `timeout` (120 seconds), and `provider_timeout` (30 seconds).
Visual uses `operation_timeout` (5 seconds); code uses `execution_timeout` (10
seconds). Code startup and shutdown can take much longer than a model decision.

Each trial's `agent/browser/` contains `trajectory.jsonl`, PNG observations and
`summary.json`. Code also writes `code-resources.json` and `code-sandbox.json` for
resource recovery. Usage and cost are copied to Harbor's agent context when
reported; missing telemetry stays unknown. Missing summaries after an early
failure do not replace the original error.

The code adapter disables fresh-browser final capture: loading an arbitrary task
again could mutate the state that Harbor grades. Last worker observations remain
explicitly untrusted; Harbor's external verifier remains authoritative. Existing
synthetic-fixture and Chatter runners keep their current final-capture behavior.

Cancellation flows through the existing runner's bounded cleanup and evidence
saving. A forced host kill cannot run that cleanup; use the recorded sandbox and
resource identities for operator recovery. Harbor only tears down its own task
environment, not a host-side sandbox left by a killed process.

## Desktop tasks

`tasks/desktop-file-invoice` uses the file manager and editor.
`tasks/desktop-invoice-handoff` adds Chatter in the desktop's browser: read a
request, file the invoice, post its total. Files and chat must both be right.

Build the images and the frontend as described in
[DESKTOP.md](../packages/harness/DESKTOP.md#xfce-desktop), put your image IDs in the
job file, then run the free checks before any paid job:

```sh
PYTHONPATH=evals uv run harbor run -c evals/jobs/desktop-checks.yaml
PYTHONPATH=evals uv run --env-file .env harbor run -c evals/jobs/desktop-qwen.yaml
```

In the checks, the good script and Harbor's oracle must earn 1, and the near miss
and nop 0. The oracle's `solve.sh` runs inside the desktop, so it has no more reach
than the agent.

How a trial maps onto Harbor's phases:

| Phase | What happens |
| --- | --- |
| environment start | fresh desktop (and Chatter world), checked for isolation |
| agent | the model acts; the desktop is then frozen, read and removed |
| verifier | `tests/test.sh` grades the saved files and SQL snapshots |

If the provider or the desktop fails, the agent raises `InfrastructureError`. Harbor
then skips grading, and the job's retry rule reruns the trial. Harbor deletes a
retried trial's own directory, but every try stays under `runtime_root` with a
`trial.json` naming its trial. Report how many were rerun beside the pass rate.

`host_environment.py` holds what the Chatter and desktop environments share: the
wait for Harbor's agent, and the byte-for-byte check on task scripts.

## Offline checks

```sh
uv run python -m unittest discover -s evals
uv run pytest -q packages/harness/tests packages/chatter-rollout/tests
```

These cover adapter configuration, target validation, mode dispatch, host-only
keys, failure/cancellation, accounting, runtime isolation checks and compatibility.
Docker/browser integration tests remain opt-in. No live paid Harbor browser run
is implied by the offline checks.

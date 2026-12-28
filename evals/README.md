# Harbor agents

- `harness_agent:HarnessAgent`: the MCP agent, for CaseOps, Gitea and Chatter.
- `browser_agent:VisualAgent`: screenshots and bounded mouse/keyboard actions.
- `browser_agent:BrowserCodeAgent`: Python/Playwright in a Docker Sandbox microVM.
- `desktop_agent:DesktopAgent`: mouse and keyboard on an XFCE desktop; see
  [Desktop tasks](#desktop-tasks).

The browser adapters are host-side agents. They reuse the existing model loops;
Harbor owns trial scheduling, task services, timeouts, teardown and reward
verification.

Every agent also writes its steps as Harbor's `agent/trajectory.json`, so
`harbor view` shows them. Its own JSONL log stays the full record.

## Browser task contract

The task's Compose file needs an `app` service that publishes port 8080 on this host:

```yaml
app:
  ports: ["127.0.0.1::8080"]
```

Docker picks a free port for every trial, and the adapter asks Docker Compose which one
it was. The agent runs on this host, not in the task's containers, so the task must run
on local Docker. The app must need no login: see [the Chatter tasks](chatter-README.md),
where the app adds the user's token itself.

Keep the verifier outside the agent's reach. It must read the final application state
itself and write Harbor's reward. `done`, `finish` and a decision limit end an attempt;
none of them claims a passing grade.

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
  -f packages/harness/browser_worker/Dockerfile.gateway packages/harness/browser_worker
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

Both are ordinary Harbor tasks. The desktop is the task's main container. The agent
runs on this host and has only the screen, mouse and keyboard, which it uses through
Harbor's `exec`. The file task has no network. In the other, the desktop reaches the
Chatter app but not its database or the internet.

Build the images once, then run the free checks before any paid job:

```sh
docker build --platform linux/arm64 -f packages/harness/desktop_image/Dockerfile.xfce \
  -t agent-desktop-xfce:local packages/harness/desktop_image
docker build -f packages/harness/desktop_image/Dockerfile.task -t desktop-world:dev .
docker build -f packages/chatter-tasks/image/Dockerfile -t chatter-world:dev .
PYTHONPATH=evals uv run harbor run -c evals/jobs/desktop-checks.yaml
PYTHONPATH=evals uv run --env-file .env harbor run -c evals/jobs/desktop-qwen.yaml
```

In the checks, the good script and Harbor's oracle must earn 1, and the near miss
and nop 0. The oracle's `solve.sh` runs inside the desktop, so it has no more reach
than the agent.

After the agent, a collect hook stops every program on the desktop and packs the files.
Then the app stops and saves its database, as in [the Chatter tasks](chatter-README.md).
A separate container without a network grades both.

If the provider or the desktop fails, the agent raises `InfrastructureError`, and the
job's retry rule reruns the trial. Harbor deletes a retried trial's own directory, so
report how many were rerun beside the pass rate.

## Offline checks

```sh
uv run python -m unittest discover -s evals
uv run pytest -q packages/harness/tests packages/chatter-tasks/tests
```

These cover adapter configuration, target validation, mode dispatch, host-only
keys, failure/cancellation, accounting, runtime isolation checks and compatibility.
Docker/browser integration tests remain opt-in. No live paid Harbor browser run
is implied by the offline checks.

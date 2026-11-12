# agent-envs

Environments for evaluating agents: a seeded world, tasks with verifiers, and an agent that operates the world through tools.

First world: **CaseOps**, a small helpdesk (customers, orders, tickets, refunds, audit) whose rules reject invalid actions the way real software would.

## Chatter UI reconstruction

The [local Chatter frontend](apps/chatter-web/README.md) implements channel switching, history and a plain-text composer over the seeded Postgres world. See the [final integration report](docs/chatter-ui/f5/report.md) for the latest 41 browser tests, 565 backend tests and source-exercised parent/reply reactions; the [thread](docs/chatter-ui/f3/report.md), [older-history](docs/chatter-ui/f2/report.md), [F1](docs/chatter-ui/f1/report.md) and [baseline](docs/chatter-ui/comparison/report.md) reports retain earlier evidence and measured fidelity gaps. Restricted Slack source assets remain in ignored scratch space.

## Run

```
uv sync
uv run pytest -q
uv run ruff check . && uv run mypy && uv run ty check
```

## Evaluate a model

With Docker running, dependencies installed (`uv sync`), and `OPENROUTER_API_KEY` in `.env`, run five trials with a pinned provider:

```sh
PYTHONPATH=evals uv run --env-file .env harbor run \
  -p tasks/triage-damaged-box -a harness_agent:HarnessAgent \
  -m deepseek/deepseek-v4.1-flash --ak only=open-inference -k 5
```

For Qwen, use `-m qwen/qwen3.6-35b-a3b --ak only=parasail`.
Use `--ak max_turns=8` to override the default 20-turn limit.
Harbor saves rewards and usage under `jobs/`; each trial's `agent/` directory
contains `episode.jsonl`, `summary.json`, and `harness.txt`.

### Browser agents in Harbor

Use `browser_agent:VisualAgent` for screenshots/actions or
`browser_agent:BrowserCodeAgent` for isolated Python/Playwright. Both reuse the
existing browser loops, with Harbor responsible for task lifecycle and grading.
See [the adapter guide](evals/README.md) for the browser-task contract, setup,
commands, and current single-origin gateway limits.

## Run an agent

Put `OPENROUTER_API_KEY=...` in `.env`. Seed and start the world in one terminal:

```sh
mkdir -p runs
uv run python -m caseops.seed runs/world.db
uv run python -m caseops.mcp_server runs/world.db
```

In another terminal, run the agent against that world:

```sh
uv run --env-file .env python -m harness tasks/triage-damaged-box/instruction.md \
  --mcp-url http://localhost:8000/mcp \
  --model deepseek/deepseek-v4.1-flash --log runs/episode.jsonl
```

Grade the resulting world (`reward: 1` means success):

```sh
uv run python tasks/triage-damaged-box/tests/verify.py runs/world.db
```

Before a new episode, stop the server, remove `runs/world.db`, then seed and start
it again. Logs in `runs/` are output, not source.

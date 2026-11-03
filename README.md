# agent-envs

Environments for evaluating agents: a seeded world, tasks with verifiers, and an agent that operates the world through tools.

First world: **CaseOps**, a small helpdesk (customers, orders, tickets, refunds, audit) whose rules reject invalid actions the way real software would.

## Run

```
uv sync
uv run pytest -q
uv run ruff check . && uv run mypy && uv run ty check
```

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

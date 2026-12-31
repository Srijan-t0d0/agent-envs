# Running things

All commands run from the repository root, after `uv sync`.

## The checks and tests

The tests need a Postgres server on port 55432. Create it once:

```sh
docker run -d --name chatter-pg -e POSTGRES_PASSWORD=chatter \
  -p 127.0.0.1:55432:5432 postgres:18.6
```

After a restart, `docker start chatter-pg` is enough. The screenshot agent's tests also need
a browser: `uv run playwright install chromium`. Then:

```sh
uv run pytest -q
PYTHONPATH=evals uv run pytest -q evals
uv run ruff check . && uv run ruff format --check . && uv run mypy
```

## Evaluate a model

This costs money. Put `OPENROUTER_API_KEY=...` in `.env`, start Docker, and build the
world with `docker build -t caseops-world:dev .`. Then run five trials with a pinned
provider:

```sh
PYTHONPATH=evals uv run --env-file .env harbor run \
  -p tasks/triage-damaged-box -a harness_agent:HarnessAgent \
  -m deepseek/deepseek-v4.1-flash --ak only=open-inference -k 5
```

For Qwen, use `-m qwen/qwen3.6-35b-a3b --ak only=parasail`.
Use `--ak max_turns=8` to override the default 20-turn limit.
Harbor saves rewards and usage under `jobs/`; each trial's `agent/` directory contains
`episode.jsonl`, `summary.json` and `harness.txt`. The
[dashboard](../packages/dashboard/README.md) shows them step by step.

The other worlds need images of their own:

- [Chatter tasks](../evals/chatter-README.md)
- [Desktop tasks](../evals/DETAILS.md#desktop-tasks)
- [Gitea tasks](../packages/gitea-world/README.md)
- [Screenshot and browser-code agents](../evals/DETAILS.md#host-preparation)

## Run an agent without Harbor

This helps when you change an agent and want to watch one run. Seed and start the world in
one terminal:

```sh
mkdir -p runs
uv run python -m caseops.seed runs/world.db
uv run python -m caseops.mcp_server runs/world.db
```

In another terminal, run the agent against that world. This calls a paid model:

```sh
uv run --env-file .env python -m harness tasks/triage-damaged-box/instruction.md \
  --mcp-url http://localhost:8000/mcp \
  --model deepseek/deepseek-v4.1-flash --log runs/episode.jsonl
```

Grade the resulting world (`reward: 1` means success):

```sh
uv run python tasks/triage-damaged-box/tests/verify.py runs/world.db
```

Before a new episode, stop the server, remove `runs/world.db`, then seed and start it
again. Git ignores `runs/`.

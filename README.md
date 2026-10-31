# agent-envs

Environments for evaluating agents: a seeded world, tasks with verifiers, and an agent that operates the world through tools.

First world: **CaseOps**, a small helpdesk (customers, orders, tickets, refunds, audit) whose rules reject invalid actions the way real software would.

## Run

```
uv sync
uv run pytest -q
uv run ruff check . && uv run mypy && uv run ty check
```

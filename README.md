# agent-envs

Environments for training and evaluating computer-use and tool-using agents.
Each one is a seeded world, tasks with independent graders, and agents that act
on the world the way a user would.

| Environment | What it is | How agents act |
| --- | --- | --- |
| **CaseOps** | A small helpdesk: customers, orders, tickets, refunds and an audit log. Its rules reject invalid actions the way real software would. | MCP tools |
| **Chatter** | A Slack-like workspace: Postgres, a Slack-shaped Web API, a React client and seeded people, channels, threads and DMs. | Screenshots, browser code (Playwright in a microVM), or MCP |
| **Desktop** | A disposable XFCE desktop (files, editor, Firefox) whose network reaches Chatter and nothing else. | Screenshots with mouse and keyboard |
| **Gitea** | A real Gitea server with a small shop repository, dozens of issues and a written issue policy. | MCP tools |

Runs go through [Harbor](https://github.com/laude-institute/harbor) jobs. Each
trial gets its own fresh world, and grading reads the final state, never the
agent's own claim of success.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/agent-envs-dark.svg">
  <img alt="How one trial runs: Harbor starts a fresh world for each trial (CaseOps, Chatter, Gitea or Desktop) and an agent that acts through MCP tools, screenshots, browser code or mouse and keys; a grader reads the final state and returns the reward" src="docs/diagrams/agent-envs-light.svg" width="100%">
</picture>

### Watch a run

A real paid trial in Chatter: a screenshot-only agent (qwen 35B) adds a reaction to the right DM in 6 actions for $0.0007, and the grader checks the database. Red rings mark where the agent clicked.

<img alt="Screenshot agent run in Chatter: opens Cho's DM, opens the reaction picker, searches check mark, picks it; the grader passes it" src="docs/media/chatter-agent-run.gif" width="100%">

### Debug a run

The [dashboard](packages/dashboard/README.md) shows whether a failure points to the agent, the environment or the model provider, with the transcript beside what the run used. Here a model gave two urgent bugs to the wrong people.

<img alt="Dashboard page of a failed Gitea run: the verdict and the two wrong assignees on top, the agent's tool calls on the left, and memory and CPU over time divided into the agent's steps on the right" src="docs/media/dashboard-rollout.png" width="100%">

## Results

Paid runs used `qwen/qwen4-35b-a3b` on OpenRouter unless a row names another model. Sample sizes are small
(3–11 trials per cell): they show where agents differ, not exact pass rates.

| Experiment | Result | Report |
| --- | --- | --- |
| Three ways into Chatter (post, thread reply, reaction) | 27/27 passed. MCP was 3–4× cheaper than screenshots or browser code. The tasks were too easy to rank the modes. | [access modes](evals/reports/chatter-access-modes.md) |
| Harder Chatter tasks (join then reply, DM, busy channel) | 41/45. Only join-then-reply separated the modes: MCP 5/5, screenshots 4/5, browser code 2/5. | [calibrated tasks](evals/reports/chatter-calibrated-tasks.md) |
| Same task after fixing a silent disabled reply box | Screenshots 5/5 with fewer steps, browser code 4/5. The remaining failure was the model typing into the wrong box. | [rerun section](evals/reports/chatter-calibrated-tasks.md#rerun-after-fixing-the-disabled-reply-box) |
| Model on the desktop: save a note in a native editor | 6/6 passed, 6–12 actions, $0.0062 total. A probe showed the model clicks in pixels, not the 0–1000 units its family documents. | [desktop](packages/harness/DESKTOP.md#model-driven-results-2026-121213) |
| Model on the XFCE desktop: file an invoice, alone and with Chatter | File task 8/9, chat and files 2/9. Six of the seven chat failures ran out of steps. Provider timeouts are rerun, not graded. | [desktop tasks](evals/reports/desktop-qwen.md) |
| Desktop executor lifecycle (scripted, no model) | Acceptance and fault cases pass: deadlines, crashes and hard kills still freeze, grade and clean up. | [executor report](packages/harness/reports/desktop-executor.md) |
| Rollout lifecycle (scripted) | Concurrency, cancellation and crash recovery leave no containers or sandboxes behind. | [Harbor check](evals/reports/chatter-operational-check.md), [custom queue](evals/reports/custom-rollout-operational-check.md) |
| Gitea issue tracker, three single jobs | 26/27 passed for about $0.0009 each. The runs exposed an unclear instruction and misleading tool replies, both fixed. | [Gitea tasks](evals/reports/gitea-tasks.md) |
| Gitea weekly review, where rules depend on each other | Qwen 7/10, DeepSeek Flash 3/5. Adding more rules had not made it harder (5/5); making them depend on each other did. | [weekly review](evals/reports/gitea-tasks.md#making-a-task-that-is-hard-for-the-right-reason) |
| Gitea crash check (scripted) | Killing Gitea during a trial gives no reward instead of a 0. | [Gitea world](packages/gitea-world/README.md) |
| Synthetic shop data | Blurring postcode and birth year takes unique people from 96.5% to 0%, but 99.1% of orders still stand out by date and amount. | [shop corpus](packages/shop-corpus/README.md) |

The paid runs in this table cost about $0.64 in total.

## How tasks are checked

Every task must pass four checks before any paid run:

1. The expected end state is written down and graded from the database or file.
2. Every agent type can reach it: a scripted run per mode in `evals/good/`.
3. Doing nothing fails: Harbor's `nop` agent.
4. Near misses fail: scripted wrong-target and cheating runs in `evals/bad/`,
   such as touching another ticket and reverting it, or reacting to a decoy.

Each task also has `solution/solve.sh`, so Harbor's `oracle` agent proves the
grader accepts a correct solution. The MCP servers call the app's API as the
acting user, never the database, so an MCP agent cannot do what that user
couldn't.

A broken world gives no reward instead of a 0. If a server crashes during a
trial, or its containers can't be removed afterwards, the verifier prints
`not graded:` with the reason and Harbor records an error. Harbor's own mean
still counts such a trial as 0, so leave trials with errors out of pass rates
and training data.

## How one trial runs in Harbor

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/harbor-trial-dark.svg">
  <img alt="Six steps of one trial: Harbor starts the task's containers, the agent works, its container is stopped, a hook saves the final state and Harbor copies it out, the world is removed, and a separate container without a network gives the reward" src="docs/diagrams/harbor-trial-light.svg" width="100%">
</picture>

## Rebuilding a small part of it

To learn what Harbor does for me, I built [a small engine](packages/rollout-engine/README.md)
that runs the same task folders. Starting containers was the easy part. The hard part was
cleaning up after the engine itself was killed. Nothing else here depends on it.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/engine-attempt-dark.svg">
  <img alt="Six steps in the engine: an attempt leaves the queue, its names are written down before anything starts, the agent works, the engine is killed while the agent keeps running, it starts again and stops what it can identify, and the attempt ends without a grade and can be retried" src="docs/diagrams/engine-attempt-light.svg" width="100%">
</picture>

## Layout

| Path | Contents |
| --- | --- |
| `packages/caseops` | CaseOps world, rules and MCP server |
| `packages/chatter` | Chatter API, seed data and MCP server |
| `apps/chatter-web` | Chatter React client and its Playwright tests |
| `packages/chatter-tasks` | The Chatter tasks' worlds and graders, and the image Harbor runs them from |
| `packages/rollout-engine` | A learning project: my own small runner for the same `tasks/`. Nothing else uses it |
| `packages/harness` | Agent loops: MCP, screenshot, browser code, desktop |
| `packages/gitea-world` | Seeded Gitea, its MCP server and grader |
| `packages/shop-corpus` | Synthetic shop records: quality checks, anonymization, load and search timings |
| `packages/dashboard`, `apps/dashboard-web` | Local web page for reading runs step by step |
| `evals/` | Harbor agents and environment, job configs, scripted good/bad runs, reports |
| `tasks/` | Harbor tasks: instruction, environment, solution and verifier |

## Run

```
uv sync
uv run pytest -q
uv run ruff check . && uv run mypy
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

The six Chatter tasks run from one image; [Chatter tasks in Harbor](evals/chatter-README.md)
shows how, and has the commands.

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

# Rollout engine

A small runner for the task folders in [`tasks/`](../../tasks), built to learn how
hard it is to rebuild what Harbor does. **Nothing in this repository needs it:**
evaluations run in Harbor.

It takes the same folder that Harbor takes, without changes: it starts the containers,
runs an agent, saves the final state, grades it and removes everything.

```text
             ┌─ harbor run ──────────── evals/ ─────────┐
tasks/NAME ──┤                                          ├── packages/harness (agent loops)
             └─ python -m rollout_engine ───────────────┘
```

Both sides use the same agent loops, but neither imports the other.
`tests/test_separation.py` fails if that changes.

## Run one task

Docker must be running, and the task's images built: see
[the Chatter tasks](../../evals/chatter-README.md#run) and
[the desktop tasks](../../evals/README.md#desktop-tasks).

```sh
uv sync --all-packages --all-extras
alias engine="uv run --no-sync python -m rollout_engine --root runs/engine"

engine attempt tasks/refund-over-limit                     # the task's own solution
engine attempt tasks/refund-over-limit --agent nothing     # must earn 0
engine attempt tasks/chatter-post --agent tools --script evals/good/chatter/post-mcp.json
```

It prints the receipt, and exits with 0 only if the grade is a pass and everything was
removed. Each attempt keeps its files in `runs/engine/ID/`.

| `--agent` | Who does the task |
| --- | --- |
| `solution`, `nothing` | the task's `solution/solve.sh`; nobody |
| `python` | a fixed Python file, in the agent's container |
| `tools` | the MCP loop, in the agent's container |
| `visual` | screenshots, mouse and keyboard in a browser on this machine |
| `browser_code` | the model's Python in a microVM; needs `--image` with the [gateway image's](../../evals/README.md#host-preparation) ID |
| `desktop` | screenshots, mouse and keyboard on the task's Linux desktop |

The last four need `--script` or a paid model: `--model NAME --approve-cost`, with
`OPENROUTER_API_KEY` set.

## Run many

A job names tasks and agents, and runs every pair:

```sh
engine submit packages/rollout-engine/jobs/every-task.json
engine run --slots 2
engine status
```

| Job in `jobs/` | Expected result |
| --- | --- |
| `every-task.json` | `solution` passes and `nothing` fails, on all tasks |
| `chatter-tools.json`, `chatter-screen.json`, `desktop.json` | the first script of each agent passes, the second fails |
| `gitea-near-misses.json` | all fail |

None of them calls a model. The engine does not count memory: use one slot for desktops,
which may take 1.5 GB each.

`cancel ID` stops an attempt, `retry ID` runs a finished one again in a new world, and
`export` packs the results after checking them for keys and passwords.

## What rebuilding it took

Starting containers and running an agent was the easy part. Most of the code is about
what happens when something goes wrong:

- **The order at the end.** Stop the agent, save the state, grade it, delete the world.
  Save before the agent has stopped, and it can still change what is graded.
- **A crash is not a failure.** If the database dies, nobody knows what the agent did, so
  there is no grade. Counting it as 0 would blame the agent.
- **The engine itself can be killed.** Every program and container is written down in
  `attempt.json` before it is started. The next `run` finds them there and removes them.
- **Process ids are reused.** Recovery stops a program only if its id, start time and
  attempt id all match. Otherwise the attempt gets `needs_attention`, and no new work
  starts until a person runs `reconcile ID`.

| Module | Job |
| --- | --- |
| `task.py` | read a task folder, and refuse what the engine cannot do |
| `settings.py` | check an agent's settings and a job before anything runs |
| `containers.py` | start, save, grade and remove one attempt's containers |
| `agent.py` | run the agent, in a process of its own |
| `attempt.py` | the order of the steps |
| `receipt.py`, `processes.py` | write down what was started, and stop it |
| `queue.py`, `supervisor.py` | keep jobs in SQLite and run them in slots |
| `recovery.py` | clean up after an engine that was killed |
| `export.py` | pack results without secrets |

## What Harbor does that this does not

Cloud sandboxes, ready-made agents, a results viewer, automatic retries, tasks with
several steps, limits on a container's network, and graders that share the agent's
container. It runs on one machine, and only tasks with a Compose file.

## Tests

```sh
uv run --no-sync pytest packages/rollout-engine/tests
ROLLOUT_ENGINE_LIVE=1 uv run --no-sync pytest packages/rollout-engine/tests/test_live.py
```

The second starts real containers: it cancels an attempt, kills the engine at two
moments and crashes a world. [An earlier version's report](reports/verification.md)
describes an engine that ran only one Chatter task, through its own containers.

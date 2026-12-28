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

## Run in Kubernetes

The same task folders run in a cluster. Name the cluster and the registry it gets its
images from; without them, everything runs in Docker as above.

```sh
packages/rollout-engine/kind/create.sh        # a local cluster and registry, in Docker

engine attempt tasks/chatter-post --agent tools --script evals/good/chatter/post-mcp.json \
  --cluster kind-rollout --kubeconfig runs/kind/config --registry localhost:5001

packages/rollout-engine/kind/delete.sh
```

`run` takes the same three options. The engine never uses kubectl's current context,
because that may be somebody's production cluster.

| Compose | Kubernetes |
| --- | --- |
| a project | a namespace, named after the attempt; deleting it removes everything |
| a service | a pod, and a name that other pods find it by |
| a network | a rule about which pods may talk; without one, a pod can reach nothing |
| a health check | a readiness probe |
| a file system in memory | a volume in memory |

- **Each service is a pod of its own.** Containers in one pod share a network, so the
  agent could open the database and change what is graded.
- **A setting that is not translated is refused.** That is why desktops, and agents that
  use a screen, still need Docker.
- **Pods end by themselves** some time after the task's limits, even if the engine never
  comes back.
- **This does not contain hostile code.** Pods share the machine's kernel. Running code
  that a model wrote needs a sandbox such as gVisor under the pod.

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

## What is saved, and when

An attempt's folder fills up while it runs, so it can be watched, and a world that dies
takes little with it:

| File | Written |
| --- | --- |
| `attempt.json` | at every step; the grade is final once `state` is `terminal` |
| `progress.jsonl` | when a stage starts |
| `resources.jsonl` | every second while the agent runs: CPU time and memory of each container |
| `agent/output.txt` | as the agent prints it |
| `agent/episode.jsonl` | for `tools`, copied out of the container every 3 seconds |
| `agent/browser/`, `agent/desktop/` | as the agent acts; these agents run on this machine |
| `artifacts/`, `verifier/` | after the agent has stopped |
| `containers.log` | if there is no grade, or a cluster could not start the world |

`progress.jsonl` and `resources.jsonl` have the format that `evals/run_recorder.py`
writes for Harbor.

If this machine can disappear too, add `--evidence-bucket NAME` to `attempt` or `run`. It
uploads the folder to `attempts/ID/` in that S3 bucket every 5 seconds and once at the
end. It needs the `s3` extra, and finds AWS credentials the way the AWS tools do.

- **The receipt is read first and sent last.** If the bucket's `attempt.json` says
  `terminal`, every other file has arrived. If it says anything else, there is no result.
- **A failed upload never changes the grade.** The next one makes up for it. If the last
  one fails, `evidence_errors` says so, and the files are still in the folder.
- **Uploads are not checked for secrets**, as `export` does. Links, hidden files outside
  `artifacts/` and the harness's own wheel are left out.

## What rebuilding it took

Starting containers and running an agent was the easy part. Most of the code is about
what happens when something goes wrong:

- **The order at the end.** Stop the agent, save the state, grade it, delete the world.
  Save before the agent has stopped, and it can still change what is graded.
- **A crash is not a failure.** If the database dies, nobody knows what the agent did, so
  there is no grade. Counting it as 0 would blame the agent. The same goes for the agent's
  own container.
- **The engine itself can be killed.** Every program and container is written down in
  `attempt.json` before it is started. The next `run` finds them there and removes them.
- **Process ids are reused.** Recovery stops a program only if its id, start time and
  attempt id all match. Otherwise the attempt gets `needs_attention`, and no new work
  starts until a person runs `reconcile ID`.

| Module | Job |
| --- | --- |
| `task.py` | read a task folder, and refuse what the engine cannot do |
| `settings.py` | check an agent's settings and a job before anything runs |
| `world.py` | what every world can do, and saving its final state |
| `docker_world.py` | a world on this machine, through Docker Compose |
| `kubernetes_world.py`, `cluster.py` | a world in a cluster; only `cluster.py` uses the Kubernetes SDK |
| `manifests.py`, `images.py` | translate the Compose file; send images to the cluster |
| `agent.py` | run the agent, in a process of its own |
| `attempt.py` | the order of the steps |
| `evidence/progress.py`, `evidence/resources.py`, `evidence/agent_log.py` | save the stages, the CPU and memory, and the agent's log as they happen |
| `evidence/store.py`, `evidence/upload.py` | keep a copy of the folder elsewhere |
| `evidence/s3_store.py` | that copy in S3; only this file uses the AWS SDK |
| `receipt.py`, `processes.py` | write down what was started, and stop it |
| `queue.py`, `supervisor.py` | keep jobs in SQLite and run them in slots |
| `recovery.py` | clean up after an engine that was killed |
| `export.py` | pack results without secrets |

## What Harbor does that this does not

Hosted sandboxes, ready-made agents, a results viewer, automatic retries, tasks with
several steps, limits on a container's network, and graders that share the agent's
container. It runs only tasks with a Compose file.

## Tests

```sh
uv run --no-sync pytest packages/rollout-engine/tests
ROLLOUT_ENGINE_LIVE=docker uv run --no-sync pytest packages/rollout-engine/tests/test_live.py
ROLLOUT_ENGINE_LIVE=cluster uv run --no-sync pytest packages/rollout-engine/tests/test_live.py
```

The last two start real containers: it cancels an attempt, kills the engine at two
moments and crashes a world. [An earlier version's report](reports/verification.md)
describes an engine that ran only one Chatter task, through its own containers.

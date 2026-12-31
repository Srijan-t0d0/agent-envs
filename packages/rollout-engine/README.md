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
`OPENROUTER_API_KEY` set. A model on [a server of your own](#use-it-from-a-trainer) needs
no approval: `--model NAME --model-url http://HOST:8000/v1`.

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
| limits of memory and CPU | the same limits, which are also reserved for the pod |
| a limit of processes | `podPidsLimit` of every machine, which the engine checks |

- **Each service is a pod of its own.** Containers in one pod share a network, so the
  agent could open the database and change what is graded.
- **A setting that is not translated is refused.**
- **The browser stays on this machine** for `visual` and `browser_code`. It reaches the
  app through one `kubectl port-forward` for each attempt, so its pages pass through the
  cluster's API. The microVM of `browser_code` needs `sbx` here, as with Docker.
- **The `desktop` agent** reaches its pod as `kubectl exec` does, with a new connection through the cluster's
  API for every action and every screenshot. For many desktops, `--desktop-access` uses
  a small server in the pod instead. `forward` keeps one connection through the API for
  each attempt. An address range such as `10.0.1.5/32` connects directly and leaves the
  API out; it must be this machine's address, on a network that reaches the pods. Rebuild
  the desktop image first if it is older than this option.
- **At most three attempts start each second**, to go easy on the cluster's API.
- **Pods end by themselves** some time after the task's limits, even if the engine never
  comes back.
- **This does not contain hostile code.** Pods share the machine's kernel. Running code
  that a model wrote needs a sandbox such as gVisor under the pod.

## Run many

A job names tasks and agents, and runs every pair:

```sh
engine submit packages/rollout-engine/jobs/every-task.json
engine run --max-running 2
engine status
```

| Job in `jobs/` | Expected result |
| --- | --- |
| `every-task.json` | `solution` passes and `nothing` fails, on all tasks |
| `chatter-tools.json`, `chatter-screen.json`, `desktop.json` | the first script of each agent passes, the second fails |
| `gitea-near-misses.json` | all fail |

None of them calls a model. `--max-running` goes up to 16 with Docker and 200 in a
cluster. With Docker, run desktops one at a time: each may take 1.5 GB, and the engine
does not count memory. A cluster does, and starts a desktop only where that much is free.

A job is one JSON file. Its paths are relative to where you run `submit`:

```json
{
  "tasks": ["tasks/refund-over-limit"],
  "agents": [{"kind": "solution"}, {"kind": "nothing"}],
  "repeats": 5,
  "retries": 2
}
```

### When a world breaks

With `retries`, an attempt whose world broke (`setup_error`, `verification_error` or
`interrupted`) is queued again in a new world, up to that many times. The old attempt
stays as evidence, and the new one names it as its `predecessor`. What an agent did is
never tried again: that would hide its failures. An engine that is stopped leaves the new
attempts in the queue for the next `run`.

An attempt that could not be cleaned up gets `needs_attention`. It may still hold its
containers, so it takes one of the `--max-running` places. By default one of them stops
all work. `--max-stuck 3` goes on while there are at most three; with more, something is
really broken, and the engine stops. `reconcile ID` cleans one up.

`cancel ID` stops an attempt, `retry ID` runs a finished one again in a new world, and
`export` packs the results after checking them for keys and passwords.

### Read the results

`status` prints every attempt. `status --summary` prints counts for each task and agent:

| Count | Attempts |
| --- | --- |
| `attempts`, `by_status` | all of them, and how they ended |
| `graded`, `passed` | those with a grade, and those of them that passed |
| `broken_worlds` | those whose world broke; they are not failures |
| `retried` | those that a newer attempt replaces |

`agent_error`, `execution_error` and `model_error` have no grade and are only in
`by_status`. Look at them before you compare agents. `model_error` means that the model's
server failed or refused; it is not retried by itself, because a wrong key or an empty
account would only fail again.

## Use it from a trainer

Serve the model you are training with an OpenAI-compatible server, such as vLLM:

```sh
vllm serve Qwen/Qwen3-8B --host 0.0.0.0 --port 8000 \
  --enable-auto-tool-choice --tool-call-parser hermes \
  --logprobs-mode processed_logprobs
```

Then ask for rollouts. Run this from the repository's folder:

```python
import asyncio
from pathlib import Path

from harness.model_server import ModelServer
from rollout_engine.rollouts import run_rollouts
from rollout_engine.settings import AgentSettings

policy = ModelServer(
    url="http://host.docker.internal:8000/v1",  # this machine, seen from a container
    model="Qwen/Qwen3-8B",
    record_tokens=True,
)


async def main() -> None:
    rollouts = await run_rollouts(
        [Path("tasks/chatter-post"), Path("tasks/refund-over-limit")],
        AgentSettings(kind="tools", model_server=policy),
        repeats=8,
        max_running=4,
        root=Path("runs/training"),
    )
    for rollout in rollouts:
        if rollout.reward is None:
            print(rollout.task, rollout.status, rollout.error, rollout.folder)
            continue
        for turn in rollout.turns:
            print(rollout.task, rollout.reward, len(turn.tokens.reply_token_ids))


asyncio.run(main())
```

- **A reward of `None` is not 0.** The world or the model server broke, so the agent did
  nothing wrong. Leave that rollout out; training on it as a failure teaches the model
  something false.
- **Each turn has the exact tokens:** `prompt_token_ids`, `reply_token_ids` and one number
  per reply token in `reply_logprobs`. Do not make them again from the text, which can
  give other tokens. If the server leaves any out, the rollout fails and says so.
- **The server decides how to sample.** The engine sends no temperature. By default vLLM
  reports log-probabilities from before the temperature was applied;
  `processed_logprobs` reports the ones it sampled with.
- **A key is optional** and comes only from `MODEL_SERVER_API_KEY`. The URL is saved with
  each attempt, so a URL with a password in it is refused.
- **`tools` calls the server from the agent's container.** The agents that use a screen
  call it from this machine, where the host is `127.0.0.1`.
- **Cancelling is safe.** The call ends only after every world has been removed.

## What is saved, and when

An attempt's folder fills up while it runs, so it can be watched, and a world that dies
takes little with it:

| File | Written |
| --- | --- |
| `attempt.json` | at every step; the grade is final once `state` is `terminal` |
| `progress.jsonl` | when a stage starts |
| `steps.jsonl` | when a step ends, also if it failed: its name, start and seconds |
| `pods.jsonl` | in a cluster, once the pods are ready: each one's machine and how long it took to start |
| `resources.jsonl` | every second while the agent runs: CPU time and memory of each container, and the bytes it received and sent |
| `agent/output.txt` | as the agent prints it |
| `agent/episode.jsonl` | for `tools`, copied out of the container every 3 seconds |
| `agent/browser/`, `agent/desktop/` | as the agent acts; these agents run on this machine |
| `artifacts/`, `verifier/` | after the agent has stopped |
| `containers.log` | if there is no grade, or a cluster could not start the world |

`progress.jsonl` and `resources.jsonl` have the format that `evals/run_recorder.py`
writes for Harbor.

### Where the time goes

`steps.jsonl` has one line for each step, such as `install-harness` or `run-grader`. The
names are in `evidence/steps.py`. The engine and the agent's process both add to it.

- **A step done in parts has a line for each part.** Pods are created and waited for in
  turn, so add up the lines with the same name.
- **The agent's turns are not in it.** They are in `agent/episode.jsonl` already.
- **Docker starts containers and waits for them in one command,** so that is one step.
- **`pods.jsonl` has what Kubernetes reports,** in whole seconds since the pod was created.
  Only the pull is more exact. `null` means that Kubernetes did not say.

The dashboard draws both: see
[where an attempt's time went](../dashboard/README.md#where-an-attempts-time-went).

### How busy the machines were

While `run` works, it also fills `monitor/` in the engine's root, for all attempts
together. A cluster forgets this as soon as it is destroyed.

| File | Written |
| --- | --- |
| `monitor/samples.jsonl` | about every 5 seconds: the CPU and memory of each machine and of this computer, and how many of the attempts' pods wait or run |
| `monitor/warnings.jsonl` | for each warning of the cluster, such as `FailedScheduling`, and again when it happens more often |
| `monitor/prices.json` | at the start, if you give `--machine-usd-per-hour` and `--cluster-usd-per-hour` |

- **`null` means that it could not be read.** The monitor goes on, and never stops or
  fails an attempt.
- **With Docker there are no machines or pods,** so only this computer is measured.
- **A machine's CPU and memory come from its kubelet,** through the cluster's API. No
  metrics-server is needed, but your login must be allowed to `get` `nodes/proxy`.
- **The kubelet measures only every 10 to 20 seconds,** so some samples repeat the last.
- **Warnings are of the whole cluster.** `attempt_id` is `null` if one is not about an
  attempt. Those from up to an hour before the run can be there too, with their own time.
  One that comes and goes between two samples is missed.

#### Network and disks

A kubelet does not measure these. Install
[node-exporter](https://github.com/prometheus/node_exporter) once in each cluster, always
naming the cluster:

```sh
kubectl --kubeconfig runs/kind/config --context kind-rollout \
  apply --filename packages/rollout-engine/infra/node-exporter.yaml
kubectl --kubeconfig runs/kind/config --context kind-rollout \
  --namespace node-exporter rollout status daemonset/node-exporter
```

Each machine in `samples.jsonl` then also has its network and disk traffic, how full its
root disk is, and the share of the time in which something waited for the CPU, memory or
disk. Without node-exporter these are `null`, and the rest works as before.

- **It listens only inside its own pod.** Agents may reach the internet, and with it every
  address in the cluster, so an open port would show them the machine. The monitor asks
  the kubelet to read it there, which needs `create` on `nodes/proxy`.
- **The rates are between two samples,** so the first is `null`, and so is the one after a
  machine started again.
- **The waiting shares need a kernel that counts them** (`/proc/pressure`).
- **On kind, the disk is Docker's.** Every other container on the computer uses it too.
- **An attempt's own traffic is in its `resources.jsonl`,** with or without node-exporter.

### Keep a copy elsewhere

If this machine can disappear too, add `--evidence-bucket NAME` to `attempt` or `run`. It
uploads the folder to `attempts/ID/` in that S3 bucket every 5 seconds and once at the
end. It needs the `s3` extra, and finds AWS credentials the way the AWS tools do.

- **The receipt is read first and sent last.** If the bucket's `attempt.json` says
  `terminal`, every other file has arrived. If it says anything else, there is no result.
- **A failed upload never changes the grade.** The next one makes up for it. If the last
  one fails, `upload_error` says so, and the files are still in the folder.
- **Uploads are not checked for secrets**, as `export` does. Links, hidden files outside
  `artifacts/` and the harness's own wheel are left out.
- **`run` also uploads `monitor/`,** every 30 seconds and at the end, to
  `monitor/ROOT-STARTED/`, such as `monitor/engine-20261229T091406Z/samples.jsonl`. A
  second `run` on the same root gets a new place, with the lines of the first one too.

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
  attempt id all match. Otherwise the attempt gets `needs_attention`, and a
  person has to run `reconcile ID`.

| Module | Job |
| --- | --- |
| `task.py` | read a task folder, and refuse what the engine cannot do |
| `settings.py` | check an agent's settings and a job before anything runs |
| `world.py` | what every world can do, and saving its final state |
| `docker_world.py` | a world on this machine, through Docker Compose |
| `kubernetes_world.py`, `cluster.py` | a world in a cluster; only `cluster.py` uses the Kubernetes SDK |
| `cluster_state.py` | what a whole cluster says about its machines, pods and warnings |
| `node_exporter.py` | turn what node-exporter counts into rates |
| `manifests.py`, `images.py` | translate the Compose file; send images to the cluster |
| `agent.py` | run the agent, in a process of its own |
| `attempt.py` | the order of the steps |
| `rollouts.py` | run attempts for a trainer, and return rewards and tokens |
| `evidence/progress.py`, `evidence/resources.py`, `evidence/agent_log.py` | save the stages, the CPU and memory, and the agent's log as they happen |
| `evidence/steps.py`, `pod_times.py` | save how long each step took, and how each pod started |
| `evidence/monitor.py`, `evidence/computer_usage.py` | save how busy the machines and this computer are, and the cluster's warnings |
| `evidence/store.py`, `evidence/upload.py` | keep a copy of the folder elsewhere |
| `evidence/s3_store.py` | that copy in S3; only this file uses the AWS SDK |
| `receipt.py`, `processes.py` | write down what was started, and stop it |
| `queue.py`, `supervisor.py` | keep jobs in SQLite and run them |
| `summary.py` | count how attempts ended |
| `recovery.py` | clean up after an engine that was killed |
| `export.py` | pack results without secrets |

## What Harbor does that this does not

Hosted sandboxes, ready-made agents, a results viewer, tasks with several steps,
limits on a container's network, and graders that share the agent's container. It runs
only tasks with a Compose file.

## Tests

```sh
uv run --no-sync pytest packages/rollout-engine/tests
ROLLOUT_ENGINE_LIVE=docker uv run --no-sync pytest packages/rollout-engine/tests/test_live.py
ROLLOUT_ENGINE_LIVE=docker uv run --no-sync pytest packages/rollout-engine/tests/test_live_rollouts.py
ROLLOUT_ENGINE_LIVE=cluster uv run --no-sync pytest packages/rollout-engine/tests/test_live.py
```

The last three start real containers. `test_live.py` cancels an attempt, kills the engine
at two moments and crashes a world. `test_live_rollouts.py` makes a trainer's call to a
stand-in for a model server. [An earlier version's report](reports/verification.md)
describes an engine that ran only one Chatter task, through its own containers.

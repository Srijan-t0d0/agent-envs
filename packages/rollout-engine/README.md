# Rollout engine

A small runner for the task folders in [`tasks/`](../../tasks). I built it to learn how
hard it is to rebuild what Harbor does. Nothing in this repository needs it: evaluations
run in Harbor.

It takes the same folder that Harbor takes, without changes, and runs it in Docker or
Kubernetes.

## 165 attempts on AWS, 80 at a time

<a href="reports/aws-run.md"><img alt="The dashboard's page for the job: 142 of 151 graded attempts passed, 80 ran at once, and one row for each attempt divided into its stages" src="../../docs/media/aws-job.png" width="100%"></a>

I ran all 15 tasks 11 times each with `qwen/qwen4-35b-a3b`. It took 16 minutes. 142 passed,
9 failed and 14 broke. The agents ran on my laptop, and 11 of the 14 broke when it lost its
connection. [The report](reports/aws-run.md) has the numbers.

## Try it

This calls no model and costs nothing. It needs Docker and uv. From the repository root:

```sh
uv sync --all-packages --all-extras
docker build -t caseops-world:dev .
alias engine="uv run --no-sync python -m rollout_engine --root runs/engine"

engine attempt tasks/refund-over-limit                     # the task's own solution
engine attempt tasks/refund-over-limit --agent nothing     # must earn 0
```

Each attempt keeps its files in `runs/engine/ID/`. The [dashboard](../dashboard/README.md)
lists only attempts from the queue, so it does not show these two. To see the same pair
there, queue them as a job:

```sh
engine submit packages/rollout-engine/jobs/refund.json
engine run
uv run --no-sync dashboard runs/engine --engine runs/engine   # open "Queue"
```

## What rebuilding it took

Starting containers and running an agent was the easy part. Most of the code is about
what happens when something goes wrong:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../../docs/diagrams/engine-attempt-dark.svg">
  <img alt="Six steps of an engine that is killed: an attempt waits in the queue, the engine writes down each name before it starts anything, the agent works, the engine is killed, it starts again and stops only what it can identify, and the attempt gets no grade and is tried again in a new world" src="../../docs/diagrams/engine-attempt-light.svg" width="100%">
</picture>

- At the end the engine stops the agent, saves the state, grades it and deletes the world,
  in that order. An agent that is still running could change what is graded.
- If the database dies, nobody knows what the agent did, so there is no grade. Counting it as 0 would blame the agent. The same goes for the agent's
  own container.
- The engine itself can be killed. Every program and container is written down in
  `attempt.json` before it is started. The next `run` finds them there and removes them.
- Process ids are reused. Recovery stops a program only if its id, start time and
  attempt id all match. Otherwise the attempt gets `needs_attention`, and a
  person has to run `reconcile ID`.

## What Harbor does that this does not

Hosted sandboxes, ready-made agents, a results viewer, tasks with several steps,
limits on a container's network, and graders that share the agent's container. It runs
only tasks with a Compose file.

## More

- [Run in Kubernetes](DETAILS.md#run-in-kubernetes), or [on AWS](infra/README.md)
- [Run many attempts](DETAILS.md#run-many)
- [Use it from a trainer](DETAILS.md#use-it-from-a-trainer), with the exact tokens of each turn
- [What is saved, and when](DETAILS.md#what-is-saved-and-when)
- [Modules](DETAILS.md#modules) and [tests](DETAILS.md#tests)

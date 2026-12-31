# agent-envs

Environments for training and evaluating AI agents that use tools and computers.
Each one is a small working world, such as a helpdesk or a chat app. An agent gets a
task in it, and a grader reads the world afterwards to see what the agent changed.

<img alt="Screenshot agent run in Chatter: opens Cho's DM, opens the reaction picker, searches check mark, picks it; the grader passes it" src="docs/media/chatter-agent-run.gif" width="100%">

*A model that sees only screenshots adds a reaction to the right message, in 6 actions for
$0.0007. Red rings mark its clicks.*

## The environments

<table>
<tr>
<td width="50%" valign="top">
<a href="packages/caseops/README.md"><img alt="The dashboard showing a model working through a CaseOps ticket with tools" src="docs/media/caseops-run.png" width="100%"></a>
<p><b><a href="packages/caseops/README.md">CaseOps</a></b><br>A small helpdesk with tickets, orders and refunds. Agents use tools (MCP). The simplest world, so start here if you are new.</p>
</td>
<td width="50%" valign="top">
<a href="packages/chatter/README.md"><img alt="The Chatter web app, open on the general channel" src="docs/media/chatter.png" width="100%"></a>
<p><b><a href="packages/chatter/README.md">Chatter</a></b><br>A Slack-like workspace with a web app. Agents use tools, screenshots or browser code.</p>
</td>
</tr>
<tr>
<td width="50%" valign="top">
<a href="packages/harness/DESKTOP.md"><img alt="A model on the Linux desktop reads a request in Chatter, files an invoice and posts its total" src="docs/media/desktop-agent-run.gif" width="100%"></a>
<p><b><a href="packages/harness/DESKTOP.md">Desktop</a></b><br>A Linux desktop with files, an editor and Firefox. Agents see the screen and use the mouse and keyboard.</p>
</td>
<td width="50%" valign="top">
<a href="packages/gitea-world/README.md"><img alt="The issue list of the seeded shop repository in Gitea" src="docs/media/gitea.png" width="100%"></a>
<p><b><a href="packages/gitea-world/README.md">Gitea</a></b><br>A real Gitea server with a small shop's issues. Agents use tools (MCP).</p>
</td>
</tr>
</table>

## Try it

You need [uv](https://docs.astral.sh/uv/) and Docker. This calls no model and costs nothing:

```sh
uv sync
docker build -t caseops-world:dev .
uv run harbor run -p tasks/refund-over-limit -a oracle   # the known solution: reward 1
uv run harbor run -p tasks/refund-over-limit -a nop      # an agent that does nothing: reward 0
```

To run a real model, or the tests, see [Running things](docs/running.md).

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/agent-envs-dark.svg">
  <img alt="How one trial runs: Harbor starts a fresh world for each trial (CaseOps, Chatter, Gitea or Desktop) and an agent that acts through MCP tools, screenshots, browser code or mouse and keys; a grader reads the final state and returns the reward" src="docs/diagrams/agent-envs-light.svg" width="100%">
</picture>

[Harbor](https://github.com/laude-institute/harbor) runs each attempt, called a trial, in
a fresh world. When the agent stops, a separate grader reads the final state and gives the
reward. If the world itself broke, the run gets [no reward at all](docs/grading.md).

## When a run fails

<a href="packages/dashboard/README.md"><img alt="Dashboard page of a failed desktop run: the verdict and warnings on top, the agent's steps on the left, its screen with the click marked on the right, and a filmstrip below" src="docs/media/dashboard-desktop-run.png" width="100%"></a>

My [dashboard](packages/dashboard/README.md) replays every step. In this run the model filed
the right invoice and posted the right message, but still failed. The dashboard noticed that
it had also added a to-do, which no passing run did. The click at step 25, meant to bring
the window forward, had hit a hidden button.

## My own rollout engine

Everything above runs in Harbor. To learn what that takes, I wrote
[my own engine](packages/rollout-engine/README.md) in Python. It runs this repository's
tasks in Docker or Kubernetes.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/engine-cluster-dark.svg">
  <img alt="Six steps of one attempt in the engine on Kubernetes: it makes a namespace, adds network rules, starts one pod for each service, the agent works through its tools, the agent's pod is deleted and the final state saved, and a grader pod without a network gives the reward" src="docs/diagrams/engine-cluster-light.svg" width="100%">
</picture>

- I ran [20 attempts on AWS](packages/rollout-engine/reports/aws-run.md) (EKS), six at a
  time, in 251 seconds. Added up over all the attempts, the agent was working for only 7%
  of the time. Deleting environments took 28%.
- If the engine is killed during a queued job, the next run removes what it left, or flags
  what it can't safely identify.
- Training code can call it from Python and get back rewards and exact token IDs. I've
  tested this with a stand-in model server, not a real training run.

## What I found

- Across six Chatter tasks, tools cost 2 to 13 times less than screenshots or browser code.
- With more rules, the model passed the Gitea review 5 out of 5 times. When the rules
  depended on each other, it passed 7 out of 10. The samples are small.
- Some failures were partly my fault. Chatter's reply box was disabled but looked enabled.
  That is fixed.

[All results and reports](evals/reports/README.md)

## Find your way around

| Path | What is in it |
| --- | --- |
| [`tasks/`](tasks) | Every task: its instruction, world, solution and grader. |
| [`packages/caseops`](packages/caseops), [`chatter`](packages/chatter), [`gitea-world`](packages/gitea-world) | The worlds |
| [`packages/chatter-tasks`](packages/chatter-tasks) | Starts and grades the Chatter tasks |
| [`packages/harness`](packages/harness/README.md) | The agents: the loops between a model and a world |
| [`evals/`](evals/README.md) | Connects the agents to Harbor; job files, scripted runs and reports |
| [`packages/rollout-engine`](packages/rollout-engine/README.md) | My own engine for Docker and Kubernetes, with Terraform for AWS |
| [`packages/dashboard`](packages/dashboard/README.md) | A web page that shows why a run failed |
| [`apps/`](apps) | The web apps of Chatter and the dashboard |

[`shop-corpus`](packages/shop-corpus/README.md) is invented shop data with privacy checks,
and [`docs/history`](docs/history/README.md) keeps old build records.

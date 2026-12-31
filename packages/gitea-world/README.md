# Gitea world

A real [Gitea](https://about.gitea.com/) 28.5.0 server (MIT licence) holding one
small shop repository, its issues and a written issue policy. An agent works on the
issues through seven MCP tools, and the grader reads Gitea's own database.

All people and issues are made up. The world's date is fixed at 15 October 2026.

<img alt="The issue list of the weekly-review world in Gitea" src="../../docs/media/gitea.png" width="100%">

## Tasks

| Task | What makes it hard |
| --- | --- |
| `tasks/gitea-triage-new-issues` | Priority follows the effect on customers. A calm report describes a payment failure and a furious one a small filter bug. |
| `tasks/gitea-close-stale-issues` | Six issues wait on a reporter, three are stale. The others were answered, are too recent, or carry `keep-open`. |
| `tasks/gitea-assign-owners` | The owner is in one table and the people on leave in another. One leave is current and one is over. |
| `tasks/gitea-weekly-review` | All three jobs over 50 open issues, with rules that depend on each other. A duplicate or a late answer can make a small bug urgent, and who gets an urgent bug depends on who already has three. |

The first three share the `storefront` world (61 issues). The review has its own world,
`weekly-review` (79 issues, 27 to change), with a longer policy.

An attempt passes only if both are true:

1. Every issue ends exactly as the task asks, and all others exactly as they began.
2. Gitea's history shows no edit outside the task's issues, even one that was undone.

`detail.json`, next to the reward, lists each wrong field.

If the tools could not reach Gitea at any point, there is no reward: the verifier stops
and Harbor records an error. A crashed server is never scored as a failed agent.

## Run

From the repository root:

```sh
uv sync --all-packages
docker buildx bake -f packages/gitea-world/image/docker-bake.hcl
PYTHONPATH=evals .venv/bin/harbor run -c evals/jobs/gitea-checks.yaml
```

The job makes no model calls. It runs 16 trials: the reference solution (reward 1),
doing nothing (0), a misread rule (0) and a stray edit (0) on each task.

## How it fits together

```text
agent container ──MCP──> tools container ──API──> Gitea container
                         holds the token          no route to the agent or internet
```

- The world is seeded once, while the image is built, and each trial
  starts from a fresh container.
- Seeding uses Gitea's API, so every row is one Gitea made itself. The API stamps
  rows with the current time, so the dates are corrected afterwards in SQL.
- The token belongs to one maintainer and allows only writing issues and
  reading the repository.
- Each world is two images with the same database. The verifier compares against the
  copy in the tools image, so build them together with the bake file.

| Module | Job |
| --- | --- |
| `model.py` | The shapes: user, label, issue, world |
| `repository.py` | People, labels and policy files |
| `task_issues.py` | Hand-written issues with their right answers |
| `background_issues.py` | Generated issues no task should touch |
| `review_policy.py`, `review_issues.py` | The same two things for the weekly review |
| `tasks.py` | Puts the worlds together; what each task must change |
| `seed_server.py` | Fills Gitea through its API |
| `seed_dates.py` | Corrects the dates in its database |
| `mcp_server.py` | The agent's tools |
| `grading.py` | Compares the finished database with the seeded one |

## Limits

- The policy answers were written and checked by one person, not by a panel.
- The agent has no browser access to Gitea yet, only the tools.

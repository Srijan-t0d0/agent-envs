# Evals

This folder connects the agents in [`packages/harness`](../packages/harness/README.md) to
Harbor, and holds the jobs I ran and [their results](reports/README.md).

## Try it

This job calls no model. It runs fixed scripts on the Chatter tasks to test the graders:
good work must earn 1, and near misses must earn 0. From the repository root:

```sh
uv sync --all-packages --extra browser
docker build -f packages/chatter-tasks/image/Dockerfile -t chatter-world:dev .
PYTHONPATH=evals uv run --no-sync harbor run -c evals/jobs/chatter-checks.yaml
```

Run the checks of a world before you pay for a model on it.

## Jobs

| World | Free checks | Paid runs | Setup |
| --- | --- | --- | --- |
| Chatter | `chatter-checks`, `chatter-screen-checks` | `chatter-calibrated` | [Chatter tasks](chatter-README.md) |
| Gitea | `gitea-checks` | `gitea-qwen`, `gitea-weekly-review-qwen` | [Gitea world](../packages/gitea-world/README.md) |
| Desktop | `desktop-checks` | `desktop-qwen` | [Desktop tasks](DETAILS.md#desktop-tasks) |

They are in `jobs/`. Each file starts with its command and what to expect. Paid runs need
`OPENROUTER_API_KEY`.

## Agents

| Harbor name | What the model uses |
| --- | --- |
| `harness_agent:HarnessAgent` | MCP tools, for CaseOps, Gitea and Chatter |
| `browser_agent:VisualAgent` | Screenshots, mouse and keyboard in a browser |
| `browser_agent:BrowserCodeAgent` | Python for a browser, in a microVM |
| `desktop_agent:DesktopAgent` | Mouse and keyboard on an XFCE desktop |

[DETAILS.md](DETAILS.md) has their options, and what a task needs before a browser agent
can use it.

## Other files

- `good/` and `bad/`: the scripts that must pass and the ones that must fail.
- `run_recorder.py`: saves CPU and memory during a job, for the [dashboard](../packages/dashboard/README.md).

# Runs dashboard

A local web page for finding out why a run went wrong: was it the agent, the environment
or the model provider?

<a href="../../docs/media/dashboard-tour.mp4"><img alt="A one-minute tour: finding a failed desktop run, replaying its steps, checking what it changed and how it was graded, then watching a 20-attempt job on AWS" src="../../docs/media/dashboard-tour.gif" width="100%"></a>

## Try it

This makes one free run, with no model, and opens it. It needs Docker, uv and Node 22.18
or later. From the repository root:

```sh
uv sync --all-packages --extra browser
docker build -t caseops-world:dev .
uv run --no-sync harbor run -p tasks/refund-over-limit -a oracle
uv run --no-sync dashboard jobs
```

Then open <http://127.0.0.1:8090>. After you pull new code, add `--build` once to rebuild
the page.

## What it shows

- **Verdict:** where to look first, and whether the environment was healthy.
- **Replay:** each message, tool call and screenshot, with the agent's clicks marked.
- **World changes:** the rows the run changed in the app, and which of them no passing run touched.
- **Grade:** what the grader wanted and what it got.
- **Performance:** time, tokens, cost, CPU and memory.
- **Queue:** the [rollout engine's](../rollout-engine/README.md) jobs as they run. Add
  `--engine` and its folder to see it.

Older runs lack some of this, and the page says what was not recorded.

[DETAILS.md](DETAILS.md) covers every page, the diagnosis rules, security and the code.

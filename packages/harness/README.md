# Harness

The agents. Each one is a loop: show a model the world, let it choose an action, do the
action, and write down what happened. They stop at a limit, and none of them grades itself.

| Agent | What the model sees and does | Start reading at | Details |
| --- | --- | --- | --- |
| Tools | Calls the world's MCP tools | `tools_agent.py` | [Running things](../../docs/running.md#run-an-agent-without-harbor) |
| Screenshots | Sees a browser, sends clicks and keys | `visual.py` | [VISUAL.md](VISUAL.md) |
| Browser code | Writes Python for a browser, run in a microVM | `browser_code.py` | [browser_worker](browser_worker/README.md) |
| Desktop | Sees a Linux desktop, sends clicks and keys | `desktop_agent.py` | [DESKTOP.md](DESKTOP.md) |

The code is in `src/harness/`. These files are shared:

- `provider.py`: the one interface every agent uses to ask a model, and a scripted
  stand-in for tests
- `openrouter.py`, `openai.py`, `model_server.py`: the real models behind it
- `attempt.py`: what the screen agents do around each decision
- `evidence.py`: saves the record of a run and removes secrets from it

[`evals/`](../../evals/README.md) connects these agents to Harbor.

```sh
uv run pytest -q packages/harness/tests
```

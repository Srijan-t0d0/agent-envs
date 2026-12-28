# Chatter tasks in Harbor

The six `tasks/chatter-*` folders are ordinary Harbor tasks. Harbor starts their
containers, runs the agent, saves the final state, grades it and removes everything.

```text
MCP agent (main) ──tools──> mcp-server ──API──> app ──SQL──> db
screen agents (this host) ──127.0.0.1:port──────┘
```

- **The agent's container shares a network only with `mcp-server`**, not with the app or
  the database, and it never holds a token: the app adds Ana's itself.
- **This is not a sandbox for an agent with a shell.** The container has internet access
  for the model's API, and Docker Desktop lets containers reach ports on the host, which
  is where the app is published. The MCP agent only has Chatter's tools.
- **Screen agents run on this host** and open the app at the port that Docker publishes
  on 127.0.0.1. Browser code runs in its own microVM; see [Harbor agents](README.md).
- **Every trial seeds its own Postgres**, so trials share no state.

## From the agent's end to a reward

1. Harbor stops the agent's container.
2. Its collect hook runs `python -m chatter_tasks.world finish`. The app stops, so
   nothing can write any more, and then it saves `final-state.json`.
3. Harbor copies `/evidence` out and removes the containers.
4. A separate container without a network compares the two saved states.

If the app, the tools or the database crashed, the verifier prints `not graded:` with
the reason and there is no reward. A broken world must not look like a failed agent.

The graders accept exactly the change the task asks for. They also allow what Chatter
does on its own: a thread reply follows its thread, and viewing a channel in the web
app moves Ana's own read markers.

## Run

```sh
docker build -f packages/chatter-tasks/image/Dockerfile -t chatter-world:dev .
PYTHONPATH=evals .venv/bin/harbor run -c evals/jobs/chatter-checks.yaml
PYTHONPATH=evals .venv/bin/harbor run -c evals/jobs/chatter-screen-checks.yaml
```

Neither job calls a model. The second needs `sbx` and the browser-code worker image.
`evals/jobs/chatter-calibrated.yaml` is the paid run and needs `OPENROUTER_API_KEY`.

Reports written before 29 December 2026 used an earlier environment,
`ChatterEnvironment`, which ran the world through a custom
engine. That engine is now [a separate project](../packages/rollout-engine/README.md)
that runs these same task folders.

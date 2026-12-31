# How tasks are graded

A grader reads the world's final state from its database or files. It never trusts the
agent's own claim of success.

## One trial

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/harbor-trial-dark.svg">
  <img alt="Six steps of one trial: Harbor starts the task's containers, the agent works, its container is stopped, a hook saves the final state and Harbor copies it out, the world is removed, and a separate container without a network gives the reward" src="diagrams/harbor-trial-light.svg" width="100%">
</picture>

## How the tasks themselves are checked

Every task must pass four checks before any paid run:

1. The expected end state is written down and graded from the database or file.
2. Every agent type can reach it: a scripted run per mode in `evals/good/`.
3. Doing nothing fails: Harbor's `nop` agent.
4. Near misses fail: scripted wrong-target and cheating runs in `evals/bad/`,
   such as touching another ticket and reverting it, or reacting to a decoy.

Each task also has `solution/solve.sh`, so Harbor's `oracle` agent proves the
grader accepts a correct solution. The MCP servers call the app's API as the
acting user, never the database, so an MCP agent cannot do what that user
couldn't.

A broken world gives no reward instead of a 0. If a server crashes during a
trial, or its containers can't be removed afterwards, the verifier prints
`not graded:` with the reason and Harbor records an error. Harbor's own mean
still counts such a trial as 0, so leave trials with errors out of pass rates
and training data.

# Chatter

Slack-compatible RL environment foundations: a documented six-method contract
in [SPEC.md](SPEC.md), plus timestamp and cursor primitives in `chatter.wire`.
The HTTP server and stateful methods are not implemented yet.

From the workspace root:

```sh
uv run --package chatter pytest packages/chatter/tests -q
```

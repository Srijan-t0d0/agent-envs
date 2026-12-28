# Chatter

A Slack-compatible workspace for reinforcement-learning tasks: a FastAPI app over
a seeded Postgres database. [SPEC.md](SPEC.md) describes the wire contract.

- `chatter.api.create_app(url)` serves Slack's Web API at `/api/{method}`. Its
  `METHODS` table lists every method: conversations, chat, reactions, users,
  files, search, stars, pins, reminders and more.
- `chatter.ui.create_ui_app(url)` adds the private `/ui/...` routes the browser
  client uses.
- `chatter.world.fresh_world()` clones a seeded Postgres template and returns its
  URL; call `drop_world(url)` after use.
- `python -m chatter.dev` runs a disposable local workspace.
- `python -m chatter.mcp_server` exposes seven tools over the Web API.

Tests need the `chatter-pg` Postgres container on `127.0.0.1:55432`.
Set `CHATTER_ADMIN_URL` to override the development admin connection.

From the workspace root:

```sh
uv run --package chatter pytest packages/chatter/tests -q
```

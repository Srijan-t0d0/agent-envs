# Chatter

A Slack-compatible workspace for reinforcement-learning tasks: a FastAPI app over
a seeded Postgres database. [SPEC.md](SPEC.md) describes the wire contract.

<img alt="The Chatter web app, open on the general channel" src="../../docs/media/chatter.png" width="100%">

This is its [web app](../../apps/chatter-web/README.md), signed in as Ana.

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

## Known differences

Some rules are not the same everywhere. They stay as they are because recorded
evaluations ran against them, and changing what agents see would make new runs
hard to compare.

- In the web app, most views follow the display-name preference, but
  Search, Files, Sent and message editing always prefer the display name, while
  Drafts and Scheduled show the real name.
- Files, Later and Activity ignore the name of a named group DM.
- The Sent list always uses the 12-hour clock.
- Some API methods accept numbers sent as text and others refuse
  them, and an empty `user` means "me" in some methods and an error in others.

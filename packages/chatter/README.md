# Chatter

Slack-compatible RL environment foundations: the original six-method contract
and a bounded reaction-removal extension
in [SPEC.md](SPEC.md), plus timestamp and cursor primitives in `chatter.wire`.
`chatter.api.create_app(url)` provides the HTTP adapter with `auth.test`,
`conversations.list`, `conversations.history`, `chat.postMessage`,
`conversations.replies`, `reactions.add` and `reactions.remove`.
`chatter.world.fresh_world()`
clones a seeded Postgres template; call `drop_world(url)` after use.

Tests need the `chatter-pg` Postgres container on `127.0.0.1:55432`.
Set `CHATTER_ADMIN_URL` to override the development admin connection.

From the workspace root:

```sh
uv run --package chatter pytest packages/chatter/tests -q
```

# Chatter web

The web app of Chatter, built with React and TypeScript. It looks and works like a small
Slack, and it reads and writes the same Postgres world as Chatter's API. It is for local
use by one person and has no login.

## Start it

You need Node 22.12 or later, uv, and the
[`chatter-pg` database](../../docs/running.md#the-checks-and-tests). From the repository
root:

```sh
uv sync
npm ci --prefix apps/chatter-web
uv run --package chatter python -m chatter.dev      # makes a new world and serves it
```

In a second terminal:

```sh
CHATTER_TEST_TOKEN=xoxp-ana npm run dev --prefix apps/chatter-web
```

Open the address that Vite prints. You are Ana, one of the invented people in the world.
Vite adds her token to each request, so the browser never sees it. Anyone who can reach
the page can act as Ana, so keep it on `127.0.0.1`.

Both ports are set in
[`dev_config.json`](../../packages/chatter/src/chatter/dev_config.json). If one is taken,
the server stops with an error. Change the port there and start both servers again.

## Stop it

Press Ctrl+C in each terminal. The first server deletes its world as it stops, and the next
start makes a new one. If you kill it with SIGKILL, its database is left behind. Delete that
one with `chatter.world.drop_world` and its exact URL.

## Test it

Stop both servers first, because the browser tests use the same ports.

```sh
cd apps/chatter-web
npx playwright install chromium
npm run format:check
npm run build
npm test
```

Every test gets its own Postgres world. `app-views.spec.ts` walks through the main views
and compares each step with a file in `tests/recordings`. If you meant to change the
interface, run `npx playwright test app-views --update-snapshots` and review the difference
like any other code.

## Read the code

Start at `src/App.tsx`, then `src/ChannelView.tsx`, which shows one channel.
[DETAILS.md](DETAILS.md) says how drafts, threads, reactions and failed sends behave, and
what is missing. [SPEC.md](../../packages/chatter/SPEC.md) describes the API.

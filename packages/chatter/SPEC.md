# Chatter: bounded Slack Web API contract

This is the target contract for a seeded Slack RL world. The package implements
`chatter.wire`, a Postgres world, and an HTTP adapter with `auth.test`,
`conversations.list`, `conversations.history`, `chat.postMessage`,
`conversations.replies` and `reactions.add`, plus the bounded `reactions.remove`
extension below. No live Slack credentials or network access are needed by the
world.

## Five wire rules

1. **Keep Slack's method names and routes.** The base URL ends in `/api/`;
   requests target `/api/auth.test`, `/api/conversations.history`, etc., not a
   new REST resource scheme. The three `conversations.*` methods accept GET and
   POST: although documented as GET, `slack_sdk` sends POST. The adapter accepts
   both verbs for every registered method, including `auth.test`.
2. **Keep the request encodings.** The adapter accepts query/form arguments
   and `application/json` object bodies for every registered method, preserving
   native JSON types (including booleans and integers). `conversations.list`
   documents form encoding, not JSON, but the adapter also permits JSON there.
   GET query arguments are strings. IDs, message timestamps and cursors stay
   strings; do not turn timestamps into JSON numbers.
3. **Authenticate the caller, not the request body.** Accept
   `Authorization: Bearer <token>` takes precedence over a form-body token,
   then a query-string token. Query-string token recognition was measured on
   **2026-11-05** against Slack's `auth.test`: no token returned `not_authed`,
   while `?token=chatter-invalid-probe` returned `invalid_auth` (no credentials
   used). A JSON-body token is ignored and removed from handler arguments;
   JSON calls can still authenticate through the header or query string.
   A missing token yields `not_authed`; an unrecognized token yields
   `invalid_auth`. A token identifies one seeded user.
4. **Report API outcomes in JSON.** Successful calls return HTTP 200 with
   `{"ok": true, ...}`; modeled API failures also return HTTP 200, with
   `{"ok": false, "error": "channel_not_found"}`. Clients must inspect `ok`, not
   merely the HTTP status. Unknown methods return `unknown_method`. Ordinary
   transport failures are not disguised as successful Slack API calls.
5. **Preserve order and opaque pagination.** Message timestamps are decimal
   Unix seconds with exactly six fractional digits, compared as integer pairs,
   never floats or lexicographic strings. Cursor-paged responses include
   `response_metadata.next_cursor`, with `""` at the end. A cursor names the next
   unread item, not an offset; a newly posted message must not shift later pages.
   Clients pass the cursor back unchanged rather than interpreting it.

## HTTP adapter

`create_app(url)` connects to a Postgres world through async SQLModel sessions.
Its lifespan creates the async engine and session factory, and disposes the
engine on shutdown. Sessions use `expire_on_commit=False` so write responses can
read committed objects without implicit async I/O.
Each world's `pool_size=2`, `max_overflow=3` caps its app at five connections to leave room for parallel worlds on the 100-connection server.
Each request owns a session; tokens identify persisted users.
The shared `METHODS` registry is read at request time; importing `chatter.api`
registers all six methods.
GET and POST `/api/{method}` requests return HTTP 200 for success and API errors,
checked in this order:

1. Unknown method: `unknown_method`, with `req_method` naming the request.
2. Authentication: missing token is `not_authed`, unknown token `invalid_auth`.
3. Body validation: broken JSON is `invalid_json`; a non-object JSON value is
   `json_not_object`. An empty JSON body is treated as `{}`. A malformed form
   body is `invalid_form_data`. Body errors are deferred until after auth.
4. Handler arguments: query arguments merged with body arguments, body wins.
   Tokens are removed before dispatch; uploaded files are ignored. Handler
   `ApiError(code, **fields)` becomes `{"ok": false, "error": code, **fields}`;
   success becomes `{"ok": true, **result}`. `require(args, name)` raises
   `missing_argument` only for absent, `None` or empty-string values.

`auth.test` returns team `Chatter`, team ID `T0000CHAT`, workspace URL
`https://chatter.test/`, and the authenticated user's name and ID.

## Postgres worlds

`chatter.models` defines SQLModel tables for users, tokens, channels, members,
messages, reactions, emoji and `world_meta`; `chatter.world` re-exports them and owns
database seeding and lifecycle. `chatter.api` owns HTTP dispatch,
`chatter.conversations` owns message, thread and reaction handlers, and
`chatter.arguments` holds shared argument checks. Message timestamps and reply-parent
references are integer microseconds (`BIGINT`); top-level parent references are
NULL. Reactions retain insertion order, with uniqueness per message/name/user.
The seeded `clock_us` value in `world_meta` is the world's frozen clock.

`fresh_world()` returns a `postgresql+psycopg` URL for a unique database cloned
with `CREATE DATABASE ... TEMPLATE ...`. A seeded template is built once and
reused; its name is `chatter_template_<fingerprint>`, using the first 32 hex
digits of SHA-256 over canonical JSON containing sorted PostgreSQL DDL rendered
from `SQLModel.metadata` and the seed values (users, tokens, channels, members,
messages, reactions, emoji and clock). Source comments do not affect it.
A Postgres advisory lock covers template checking, creation and obsolete-template
cleanup only; clones run outside it. Once the current template is ready, other
`chatter_template_*` databases are dropped, never worlds or unrelated databases.
Concurrent callers must use the same schema/seed version: another fingerprint's
cleanup can remove a template between unlocking and cloning.
Templates are marked ready only after seeding commits, then disallow connections. Interrupted
builds are replaced automatically.
`drop_world(url)` force-drops a generated world even with open connections.
Lifecycle operations use `CHATTER_ADMIN_URL`; API connections use the returned
world URL. CaseOps storage is independent and remains SQLite.

## Common conventions and errors

All six methods require authentication. `not_authed` and `invalid_auth` are
possible on each; methods with required arguments additionally return
`missing_argument` if one is absent. `auth.test` and `conversations.list` have
no required method-specific arguments, so cannot produce `missing_argument`
for those arguments. Empty required IDs count as missing. Method-specific
errors below are in addition to authentication/required-argument errors.

The world has users, channel membership, archived channels, text messages,
threads and a finite seeded set of valid emoji names. Private channels are
visible only to members. Public channels may be listed without membership,
but reading/posting requires membership in this deliberately bounded world.
An inaccessible private channel is reported as `channel_not_found` rather than
leaking its existence. No permissions or scopes beyond these rules exist.
Membership failures use `not_in_channel` for history/posting and `no_permission`
for replies/reactions, following the methods' documented error vocabularies.
Malformed argument types use `invalid_arguments` unless a more specific error
below applies; this is separate from clamping an integer limit.

Only the arguments listed below are supported. Defaults apply when optional
arguments are omitted. A page can be empty; the next cursor, not its item count,
is the authoritative end-of-pagination signal.

Method validation stops at the first failing check, in this order:

- `chat.postMessage`: missing channel → channel visibility → membership
  (`not_in_channel`) → archived → text → thread target (`invalid_arguments`).
- `conversations.replies`: missing channel → channel visibility → membership
  (`no_permission`) → missing ts → thread target (`thread_not_found`) → cursor.
- `reactions.add`: missing channel → channel visibility → membership
  (`no_permission`) → archived → missing timestamp → malformed timestamp
  (`bad_timestamp`) → message existence → missing name → emoji registry
  (`invalid_name`) → duplicate reaction (`already_reacted`).

### `auth.test`

- **Arguments:** no method-specific arguments.
- **Response:** `ok`, `url` (workspace URL), `team` (workspace name), `user`
  (username), `team_id`, `user_id`.
- **Errors:** authentication errors only.

### `conversations.list`

- **Arguments:** `cursor` (default `""`), `limit` (default 100),
  `exclude_archived` (default false), `types` (comma-separated
  `public_channel,private_channel`, default `public_channel`).
- **Response:** `ok`, `channels` (channel objects),
  `response_metadata: {"next_cursor": "..."}`.
- **Behavior:** list only channels visible to the caller, respecting type and
  archive filters. Use stable channel-ID order. Apply archive filtering after
  selecting a virtual page, so a short/empty page can still have a next cursor.
  Channel-list cursors are opaque and separate from timestamp cursors; they
  identify the next channel in the unfiltered sequence.
- **Errors:** `invalid_cursor` for malformed/unknown channel cursors;
  `invalid_limit` for a non-integer limit; `invalid_types` for unsupported channel
  types. Integer limits are clamped to 1..999 (the clone's chosen policy).

### `conversations.history`

- **Arguments:** required `channel`; optional `cursor` (default `""`),
  `limit` (default 100).
- **Response:** `ok`, `messages` (message objects), `has_more`,
  `response_metadata: {"next_cursor": "..."}`. `has_more` is true exactly when
  this bounded cursor-only implementation has another page.
- **Behavior:** newest first, numeric timestamp order. Return channel timeline
  messages, not ordinary thread replies. A reply is read through
  `conversations.replies`. Integer limits clamp to 1..999, not `invalid_limit`.
- **Errors:** `channel_not_found`, `not_in_channel`, `invalid_cursor`,
  `invalid_limit` for a non-integer limit.

### `conversations.replies`

- **Arguments:** required `channel`, `ts` (parent or reply timestamp); optional
  `cursor` (default `""`), `limit` (default 1000, clamped to 1..999 in this
  bounded clone). This method's default differs from `history_page`.
- **Response:** `ok`, `messages`, `has_more`,
  `response_metadata: {"next_cursor": "..."}`.
- **Behavior:** parent first, then replies oldest first, with pagination over
  that sequence. Every returned message has `thread_ts` equal to the parent's ts.
  The parent appears on the first page only; a cursor names the next reply by ts
  and must belong to this thread. A message without
  replies returns a one-message thread. A reply's `ts` resolves to its parent
  thread. `thread_ts` on replies refers to the parent, not another reply.
  History's descending helper is not used to sort thread pages.
- **Errors:** `channel_not_found`, `no_permission`, `thread_not_found` (invalid
  timestamp or no message at `ts`), `invalid_cursor`.

### `chat.postMessage`

- **Arguments:** required `channel`; `text`; optional `thread_ts` (parent
  timestamp). Since blocks and attachments are unsupported, nonempty text is
  necessary for a successful call.
- **Response:** `ok`, `channel`, `ts`, `message` (the posted message object).
- **Behavior:** append as the authenticated user, using
  `make_ts(world_meta.clock_us, last channel timestamp)`, never real time.
  Lock the channel row with `SELECT ... FOR UPDATE` before reading its last
  timestamp; the lock lasts through the insert commit. Timestamps are unique
  per channel, not globally. `thread_ts` posts a reply; a reply target resolves
  to its parent thread. The parent's derived `reply_count` increases; omitted
  `thread_ts` posts to the channel timeline. No implicit channel joins.
  Failed calls persist no changes.
- **Errors:** `channel_not_found`, `not_in_channel`, `is_archived`, `no_text`
  (text absent or empty), `invalid_arguments` (malformed/unknown `thread_ts`).
  The latter is an explicit clone validation policy; the current method page
  does not list `thread_not_found` for posting.

### `reactions.add`

- **Arguments:** required `channel`, `timestamp` (message timestamp), `name`
  (emoji name without surrounding colons).
- **Response:** `{"ok": true}`.
- **Behavior:** add the authenticated user's reaction to a message or reply.
  Each `(channel, timestamp, user, name)` can exist only once. Update the
  message's reaction `users` and `count` together. Valid names come from the
  world's `emoji` table, not a Python constant. Reactions are grouped by name
  in first-reaction order, with users in reaction insertion order.
  Only PostgreSQL unique violation `23505` on the named
  `reaction_message_name_user_key` constraint becomes `already_reacted`;
  other integrity failures propagate.
- **Errors:** `channel_not_found`, `no_permission`, `is_archived`,
  `bad_timestamp` (malformed timestamp), `message_not_found`, `invalid_name`
  (not in the world's emoji registry), `already_reacted`.

## Kept object shapes

These are projections of Slack's documented example objects, not new wire
formats. Additional fields in Slack's full objects are intentionally omitted.
IDs in these examples are illustrative, not the required seed.

### Channel

```json
{
  "id": "C012AB3CD",
  "name": "general",
  "is_channel": true,
  "is_private": false,
  "is_archived": false,
  "is_member": true,
  "num_members": 4
}
```

`is_member` is relative to the caller; `num_members` is the number of current
members. `is_channel` is true for the supported public/private channels.

### Message

```json
{
  "type": "message",
  "user": "U012AB3CD",
  "text": "Hello world",
  "ts": "1512085950.000216",
  "thread_ts": "1512085950.000216",
  "reply_count": 1,
  "reactions": [
    {"name": "thumbsup", "users": ["U023BECGF"], "count": 1}
  ]
}
```

`type`, `user`, `text`, `ts` are always present. A thread parent includes
`reply_count` and `thread_ts` equal to its own string timestamp. Replies include
`thread_ts` with the parent's string timestamp. `reactions` is omitted when empty; unlike a large real Slack
workspace, this world returns all reacting user IDs, so `count == len(users)`.
Channel identity comes from the containing response, not an invented `channel`
field on every message.

### User

```json
{
  "id": "U012AB3CD",
  "name": "spengler",
  "real_name": "Egon Spengler",
  "is_bot": false,
  "deleted": false
}
```

Users are seeded world objects. There is no `users.list` method in this subset;
`auth.test` exposes the current user's ID and username, not this whole object.

## Local timestamp and cursor primitives

- `ApiError(code, **fields).code` preserves the Slack error code; `.fields`
  stores extra response fields (an independent empty dict by default).
- `ts_key` accepts ASCII `[0-9]+\.[0-9]{6}` only and returns integer seconds and
  microseconds; all other string formats raise `ValueError`.
- `make_ts(now_us, last)` uses Unix microseconds, emitting now if after last,
  otherwise last plus one microsecond. It uses integer arithmetic and carries
  across second boundaries. Negative resulting Unix time raises `ValueError`.
- `encode_cursor(ts)` returns padded URL-safe base64 of UTF-8 `ts:<timestamp>`.
  `decode_cursor` validates base64, UTF-8, the `ts` kind and the timestamp;
  failures become `ApiError("invalid_cursor")`.
- `history_page(messages, cursor, limit=100)` returns a new list in descending
  timestamp order without changing the input. Missing/empty cursor starts at
  the newest item; otherwise include the cursor's named message. Next cursor
  identifies the first unread message, or is `""` when exhausted. A well-formed
  cursor whose message is absent also yields `invalid_cursor`. Integer limits
  clamp to 1..999. Messages are assumed to have unique valid timestamps within
  the supplied channel timeline. This helper is not the channel-list or
  ascending-thread paginator.

## Implemented refinement extensions

The original six-method contract above remains the compatibility baseline.
The approved refinement adds the bounded seventh method and display metadata
below; see [the implementation gates](../../docs/chatter-ui/implementation-plan.md).
Older-history and thread UI reuse existing methods. No new history/thread route,
message store, schema migration or replacement authentication system was added.

### `reactions.remove`

- **Route/client:** `/api/reactions.remove`, using the existing dispatch/auth/body
  conventions and unchanged `slack_sdk.WebClient.reactions_remove`. Verify over a
  real socket against a disposable Postgres world, not a mocked SDK response.
- **Supported target:** a channel message or reply, identified by `channel` and
  `timestamp`, with an emoji `name`. File/file-comment targets remain unsupported;
  explicitly supplied file selectors are rejected as `invalid_arguments` rather
  than risking a mutation of a different target.
- **Response:** HTTP 200 with `{"ok": true}` on success; modeled failures retain
  the existing HTTP-200 `{"ok": false, "error": ...}` convention.
- **Behavior:** remove only the authenticated user's matching reaction. Other
  users' rows, other messages, remaining insertion order and unrelated state stay
  unchanged. Remove an empty reaction group from subsequent message projections;
  otherwise update `users` and `count` together. Concurrent removals of the same
  row yield one success and one `no_reaction`, without partial writes.
- **Validation:** after the existing authentication/body checks and unsupported
  selector check, a missing/empty message-target pair returns `no_item_specified`.
  Then apply channel visibility (`channel_not_found`) and membership
  (`no_permission`), timestamp validation (`bad_timestamp`), message existence
  (`message_not_found`), required name (`missing_argument`), name/registry
  validation (`invalid_name`), and caller-owned reaction existence (`no_reaction`).
  Malformed argument types follow the existing validation conventions.
- **Bounded policy:** an absent reaction or another user's reaction returns
  `no_reaction`, never a successful deletion of another user's row. Members may
  remove their own reactions from archived channels; this is an explicit clone
  policy, not a measured claim about live Slack. Adding to an archived channel
  retains its existing `is_archived` behavior.
- **Gate:** preserve all original six-method tests, add SDK success/error cases,
  independent SQL invariants and concurrent-removal checks before exposing the UI.

Slack's [removal method documentation](https://docs.slack.dev/reference/methods/reactions.remove/)
was consulted during preparation (2026-11-06). It documents message targets,
`{"ok": true}`, `no_item_specified`, `no_reaction` and the relevant error names.
The message-only scope, registry checks, validation precedence and archived-channel
policy above are deliberate bounded choices; SDK compatibility is not a claim of
full Slack behavioral parity.

### UI display metadata

The authenticated `/ui/bootstrap` response includes `emoji_names: list[str]`,
reading public names from this world's emoji registry in stable sorted order.
The current user/user-display fields and HTTP-401 auth behavior are preserved;
no tokens, memberships or hidden channel state are exposed. This is UI metadata,
not an invented Slack `emoji.list` method. The frontend validates the additive
field and uses it as the picker authority; generated wire schemas/types remain
deferred.

## Out of scope

- OAuth flows, scopes, token provisioning/revocation, enterprise organizations,
  workspace administration, Slack Connect and real Slack integration.
- Rate limits, retry headers, billing tiers and tier-specific history limits.
- Blocks, attachments, files, uploads, rich-text rendering, unfurls, markdown
  transformations and notification delivery. Text is stored as provided.
- DMs/group DMs, channel creation/joins/invites, membership mutation and channel
  name addressing. Calls use seeded channel IDs.
- Edits, deletes, scheduled/ephemeral messages, bot impersonation, thread
  broadcasts, message subtypes and realtime events/RTM/socket mode.
- `oldest`, `latest`, time-window/inclusive pagination, full Slack metadata,
  custom emoji management. Only the bounded message/reply reaction removal above
  is supported; file/file-comment targets remain unsupported.
- All unlisted methods and error codes: do not fake enterprise/scope failures.
- RL reset/step/reward remain later implementation work.

## Fidelity test

**Fidelity test:** `slack_sdk`, pinned as `slack-sdk==3.45.0`,
pointed at the clone using only `WebClient(token=..., base_url=... + "/api/")`
must work unchanged for the original six methods and bounded removal extension:
normal SDK calls, pagination, thread
ordering, and `SlackApiError` on `ok: false`. A real-port integration test
verifies `auth.test` success and failure, plus the SDK's history and channel
paging iterators, a threaded post, a reaction, thread paging at limit two, and
20 simultaneous posts to one channel with consecutive frozen-clock timestamps.
Removal additionally verifies parent/reply SDK calls, ownership-preserving SQL
state and concurrent same-row removal.

## Sources

- [Web API usage](https://docs.slack.dev/apis/web-api/)
- [Cursor pagination](https://docs.slack.dev/apis/web-api/pagination/)
- [auth.test](https://docs.slack.dev/reference/methods/auth.test/)
- [conversations.list](https://docs.slack.dev/reference/methods/conversations.list/)
- [conversations.history](https://docs.slack.dev/reference/methods/conversations.history/)
- [conversations.replies](https://docs.slack.dev/reference/methods/conversations.replies/)
- [chat.postMessage](https://docs.slack.dev/reference/methods/chat.postMessage/)
- [reactions.add](https://docs.slack.dev/reference/methods/reactions.add/)
- [reactions.remove](https://docs.slack.dev/reference/methods/reactions.remove/)
- [Conversation object](https://docs.slack.dev/reference/objects/conversation-object/)
- [Message example](https://docs.slack.dev/reference/events/message/)
- [Pinned SDK release](https://pypi.org/project/slack-sdk/3.45.0/)
- [User object](https://docs.slack.dev/reference/objects/user-object/)

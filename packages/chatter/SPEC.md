# Chatter: bounded Slack Web API contract

This is the target contract for a seeded Slack RL world, not a claim that the
server exists today. This package currently implements only `chatter.wire` and
its tests. No live Slack credentials or network access are needed by the world.

## Five wire rules

1. **Keep Slack's method names and routes.** The base URL ends in `/api/`;
   requests target `/api/auth.test`, `/api/conversations.history`, etc., not a
   new REST resource scheme. The three `conversations.*` methods use GET;
   `auth.test`, `chat.postMessage` and `reactions.add` use POST.
2. **Keep the request encodings.** Accept query/form arguments and, on methods
   documenting JSON support, `application/json` objects with native booleans and
   integers. `conversations.list` documents form encoding, not JSON bodies.
   GET arguments are strings. IDs, message timestamps and cursors stay
   strings; do not turn timestamps into JSON numbers.
3. **Authenticate the caller, not the request body.** Accept
   `Authorization: Bearer <token>`; query/form `token` is supported for legacy
   clients. JSON calls use the header. A missing token yields `not_authed`; an
   unrecognized token yields `invalid_auth`. A token identifies one seeded user.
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
- **Errors:** `channel_not_found`, `not_in_channel`, `invalid_cursor`.

### `conversations.replies`

- **Arguments:** required `channel`, `ts` (parent or reply timestamp); optional
  `cursor` (default `""`), `limit` (default 1000, clamped to 1..999 in this
  bounded clone). This method's default differs from `history_page`.
- **Response:** `ok`, `messages`, `has_more`,
  `response_metadata: {"next_cursor": "..."}`.
- **Behavior:** parent first, then replies oldest first, with pagination over
  that sequence. The parent appears on the first page only. A message without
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
- **Behavior:** append as the authenticated user, using a monotonic timestamp.
  `thread_ts` posts a reply and updates the parent's `reply_count`; omitted
  `thread_ts` posts to the channel timeline. No implicit channel joins.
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
  message's reaction `users` and `count` together.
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
  "reply_count": 1,
  "reactions": [
    {"name": "thumbsup", "users": ["U023BECGF"], "count": 1}
  ]
}
```

`type`, `user`, `text`, `ts` are always present. `reply_count` is included for a
thread parent. Replies additionally include `thread_ts` with the parent's
string timestamp. `reactions` is omitted when empty; unlike a large real Slack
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

- `ApiError(code).code` preserves the Slack error code.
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
  custom emoji management and reaction removal.
- All unlisted methods and error codes: do not fake enterprise/scope failures.
- The HTTP server, persistent world, RL reset/step/reward and actual SDK
  integration test are later implementation work, not part of these primitives.

## Fidelity test

**Fidelity test:** `slack_sdk`, pinned as `slack-sdk==3.39.0`,
pointed at the clone using only `WebClient(token=..., base_url=... + "/api/")`
must work unchanged for these six methods: normal SDK calls, pagination, thread
ordering, and `SlackApiError` on `ok: false`. This is a required future
integration test, not an assertion that SDK compatibility has already passed.

## Sources

- [Web API usage](https://docs.slack.dev/apis/web-api/)
- [Cursor pagination](https://docs.slack.dev/apis/web-api/pagination/)
- [auth.test](https://docs.slack.dev/reference/methods/auth.test/)
- [conversations.list](https://docs.slack.dev/reference/methods/conversations.list/)
- [conversations.history](https://docs.slack.dev/reference/methods/conversations.history/)
- [conversations.replies](https://docs.slack.dev/reference/methods/conversations.replies/)
- [chat.postMessage](https://docs.slack.dev/reference/methods/chat.postMessage/)
- [reactions.add](https://docs.slack.dev/reference/methods/reactions.add/)
- [Conversation object](https://docs.slack.dev/reference/objects/conversation-object/)
- [Message example](https://docs.slack.dev/reference/events/message/)
- [Pinned SDK release](https://pypi.org/project/slack-sdk/3.39.0/)
- [User object](https://docs.slack.dev/reference/objects/user-object/)

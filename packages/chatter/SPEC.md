# Chatter: bounded Slack Web API contract

This is the target contract for a seeded Slack RL world. The package implements
`chatter.wire`, a Postgres world, and an HTTP adapter with `auth.test`,
`conversations.list`, `conversations.history`, `chat.postMessage`,
`conversations.replies` and `reactions.add`, plus the bounded `reactions.remove`
extension, channel-management methods, bounded scheduled-message methods, and
`users.list` and `users.info` projections below. No live
Slack credentials or network access are needed by the world.

This document records the current bounded implementation, not proof of a completed vertical. Apply the [vertical completion policy](../../docs/history/chatter-ui/README.md#vertical-completion-policy) to required public API fields and behavior as well as UI and persistence; documented omissions are gaps where required by the vertical.

## Forwarding backend (bounded, not a completed vertical)

Normal UI receipts under `.local/chatter-ui/verticals/02-message-lifecycle/continuation-20261112/` document self-DM and public-channel root forwarding, quote-only copies, immutable quoted content, and removal in editing. The backend supports a member's live ordinary message or reply in an IM or public or private channel to one joined, nonarchived public or private channel or existing IM. Group sources and destinations, new IM creation and multi-target forwarding remain unimplemented; this is not UI acceptance. Source-channel archival does not prevent reading a permitted source.

Authenticated `POST /ui/forward` accepts `source_channel`, `source_ts`, `channel`, optional `text` and `blocks`, and, for scheduling, all three of canonical client UUID `id`, `date`, and `time`, plus optional boolean `remember_time`. It locks both channel rows in ID order, checks membership and builds an independent snapshot from the source. The stored snapshot includes `channel`, `ts`, `thread_ts`, `user`, `author_name`, `text`, `blocks`, `kind`, `label`, `permalink`, and `is_private`. The display DTO also includes a viewer-specific `origin_deleted` flag; a nonmember sees a private channel origin as `Private channel`. `thread_ts` is required and nullable: for a reply it is the canonical parent timestamp; for a root it is the root timestamp only when it has a live reply at copy time, otherwise null. A non-null value adds `thread_ts` and `cid` query parameters to the copied message's permalink, whose path always identifies the actual source message. A live reply remains eligible even if its parent was deleted. This provenance is frozen in the copy, including if replies are added or deleted later. Forwarding an existing copy with outer text or blocks quotes only that outer content and its source-copy origin, not its inner attachment. Forwarding a quote-only copy reuses its stored snapshot without consulting the original or its current permissions. The actual source copy still requires membership. IM labels are always `Direct Message`; public channel labels use the channel name. `/ui/history` and `/ui/replies` include the DTO for live copies. Public history, replies and mutation responses never expose that DTO. Instead they expose the intentionally shared quote as a standard legacy attachment with `author_name`, `text`, `fallback`, `title`, `title_link`, `ts`, and optional `blocks`. This is a compatibility projection, not an observed source wire schema. Destination membership permits reading the shared quote, not the source conversation.

An explicit empty text update retains the quote. `attachments: []` removes an existing quote only with nonempty remaining text or blocks; arbitrary attachment replacements are rejected. Deleting a copy clears its snapshot and its display tombstone has no content. Changes to or deletion of the original do not alter copies.

Scheduled forwarding stores a server-built private message-link envelope and ordinary URL-only rich-text link; compose working copies preserve it only while the URL remains. The revision-checked `remove_link_preview` command disables the cached preview without deleting the link. At manual or natural delivery, the server reauthorizes the actual source and freezes a fresh quote; inaccessible or deleted sources fall back to the body without a quote. Disabled previews are not regenerated. Root link-unfurl references remain bare even when an immediate-forward snapshot has live-thread context. The nullable JSON columns change the fresh-world template fingerprint. Existing persisted worlds are not migrated; use a freshly primed world. No persisted-world migration has been performed.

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
registers the methods listed in this specification.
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
`chatter.conversations`, `chatter.channel_management`, `chatter.messages` and
`chatter.reactions` own the handlers named after them, and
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
Schema/seed changes produce a new template and newly generated disposable worlds;
existing world databases are not migrated. In particular, worlds created before
channel topic/purpose metadata, `Channel.kind`/`dm_key`, user profile fields, or user/channel `locale` were added are incompatible with
the current models and must be recreated; recreation discards their data. There
is no persistent-world migration convention or automatic in-place upgrade.
`drop_world(url)` force-drops a generated world even with open connections.
Lifecycle operations use `CHATTER_ADMIN_URL`; API connections use the returned
world URL. CaseOps storage is independent and remains SQLite.

## Common conventions and errors

All registered methods require authentication. `not_authed`, `invalid_auth` and
`account_inactive` (a credential for a deactivated user) are possible on each;
deactivated identities are rejected before method-specific validation or writes.
Internal UI routes likewise return HTTP 401 for deactivated credentials. Active
callers can still read a deactivated person's profile; history and memberships are
not erased by deactivation. Methods with required arguments additionally return
`missing_argument` if one is absent. `auth.test` and `conversations.list` have
no required method-specific arguments, so cannot produce `missing_argument`
for those arguments. Empty required IDs count as missing. Method-specific
errors below are in addition to authentication/required-argument errors.

The world has users, channel membership, archived channels, text messages,
threads and a finite seeded set of valid emoji names. Private channels are
visible only to members. Public channels may be listed without membership,
but reading/posting requires membership in this deliberately bounded world.
An inaccessible private channel is reported as `channel_not_found` rather than
leaking its existence. Each token also carries OAuth scopes: a method whose
scope is not granted answers `missing_scope` with `needed` and `provided`. User
tokens hold every user scope unless the seed lists theirs.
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
- Workspace `team`, `team_id` and `url` are persisted in `world_meta` and seeded
  into each isolated world. User/conversation projections use the same identity;
  workspace metadata participates in the template content fingerprint.
- **Errors:** authentication errors only.

### `conversations.list`

- **Arguments:** `cursor` (default `""`), `limit` (default 100),
  `exclude_archived` (default false), `types` (comma-separated
  `public_channel,private_channel,im,mpim`, default `public_channel`).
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

### `conversations.info` and `conversations.members` (bounded reads)

- Both require `channel`; public channels are visible without joining, while
  private channels and IM/MPIM require membership and otherwise return
  `channel_not_found`. A token without `channels:read` gets
  `missing_scope`.
- `info` returns persisted identity (`id`, `name`, `name_normalized`,
  `context_team_id`), creation, type, archive and caller-membership flags.
  IM/MPIM objects include current member IDs; IM also identifies the other `user`
  (the caller for a self-DM). `include_num_members=true` adds a count;
  it is absent by default. `include_locale=true` adds the persisted conversation
  locale as `channel.locale`; it is absent otherwise. Channel topic and purpose
  include persisted `value`, `creator`, and `last_set`; unread and shared metadata
  are not modeled.
- `members` returns ordered user IDs and a cursor (default limit 100; integer
  limits clamp to 1..999). Cursors are channel-bound; malformed, unknown and
  cross-channel cursors return `invalid_cursor`. Membership comes from Postgres.
  These are bounded projections, not complete Slack conversation objects.

### `conversations.open` (bounded DM implementation)

- Accepts `users` (1–8 comma-separated IDs) or an existing `channel`, plus
  `return_im` and `prevent_creation`. Exact member sets, including the caller,
  are idempotent across ordering and concurrent opens; creation is serialized by
  a Postgres transaction advisory lock and a unique member-set key. IM/MPIM
  membership and messages persist in the same world. Only members can discover,
  resume, read or post to a DM. Self-DM is a clone policy, not a measured Slack
  API behavior. Deleted and unknown recipients are rejected.
- The default response contains only the ID; `return_im=true` returns the
  persisted conversation projection from `conversations.info`, including
  membership. For MPIM opens by `users`, returned `members` preserves supplied
  recipient order and appends the caller if absent; canonical member-set identity
  remains order-independent. Channel-ID opens and info/list use stable member-ID
  order. Existing conversations also return `no_op` and `already_open`.
  Unread/open state, scopes, DM close state, external users and app-install
  distinctions belong to other verticals and are not fabricated here.
  `conversations.list` includes a Chatter display `members` projection;
  `conversations.members` remains the paged public membership method.
  `is_channel` is true for channel-kind and modern MPIM conversations, and false
  for IM, matching the directly probed app-inclusive MPIM. The live bot response
  omitted `members`; this clone's ordered member array is an explicit display/
  compatibility extension, not evidence that every Slack token receives that field.
  Human-token member-array shape remains unverified in the reference workspace.
- Errors include `users_list_not_supplied`, `invalid_arguments`,
  `too_many_users`, `user_not_found`, `user_disabled`, `channel_not_found`, and
  `method_not_supported_for_channel_type`. No rate-limit enforcement.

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

### `chat.update` and `chat.delete` (bounded text/rich implementation)

Both require `channel` and `ts`, membership, and authorship; private nonmembers
receive `channel_not_found`, public nonmembers `no_permission`, and other authors
`cant_update_message` / `cant_delete_message`. Archived conversations return
`is_inactive`. Update accepts `text` or supported `blocks` and returns `channel`,
`ts`, `text`, and a bounded message projection. Text/fallback is limited to 4,000
characters. Nonempty blocks without text generate a fallback; text without blocks
removes prior formatting. Explicit `blocks: []` removes blocks and retains previous
text when text is omitted; null is not the same as that empty-array operation.
It records an `edited` user and deterministic, monotonically increasing timestamp
using the world clock. Attachments, `markdown_text`, metadata, files and broadcasting
remain unsupported. Delete returns `channel` and `ts`, clears stored text, blocks and reactions,
and retains a deleted row so reply foreign keys remain intact. Deleted messages
are omitted from history and reply counts, and cannot be mutated or reacted to.
Replies to a deleted parent remain in storage. The public `conversations.replies`
currently rejects that thread with `thread_not_found`. A member may post a new
reply using the retained deleted root timestamp, or a live reply timestamp,
including when no live replies remain; deleted reply targets are rejected. This
local posting behavior is based on observed source UI, not a verified Slack public
API contract. The authenticated internal `/ui/history` and `/ui/replies` display
contracts below make existing replies discoverable without asserting a Slack
public tombstone shape. Neither API models scopes, admin deletion policy,
message edit windows, or full Slack message objects. See official
[`chat.update`](https://docs.slack.dev/reference/methods/chat.update/) and
[`chat.delete`](https://docs.slack.dev/reference/methods/chat.delete/).

### Internal deleted-thread display reads

`GET /ui/history?channel=…&limit=…&cursor=…` and
`GET /ui/replies?channel=…&ts=…&limit=…&cursor=…` require a bearer token.
They use the same authorization, limits, cursor ordering, envelopes, and ordinary
message projections as their public counterparts. Authentication failures are
HTTP 401; authorized Slack-shaped errors use `{ok:false,error:...}`. The Vite
local-only proxy injects its server-side token for these exact paths.

A deleted root with at least one live reply appears in display history as exactly
`{ts, thread_ts: ts, deleted: true, reply_count}`; deleted roots with no live
replies are omitted from display history. Display replies accepts a deleted root
or a live reply's timestamp and returns that same sanitized root placeholder on
the first page, followed by nondeleted replies in chronological, cursor-paginated
order. A direct lookup of a deleted root with no remaining replies returns a
placeholder with count zero. Deleted replies are omitted. No deleted root author,
text, edited metadata, reactions, or public Slack `subtype` is exposed. Public
history still omits the root; public replies still rejects the deleted-root thread.
This is a Chatter UI contract, not a documented Slack Web API projection.

Frontend integration uses these routes to display the placeholder and retain thread navigation; see the [message lifecycle evidence and gaps](../../docs/history/chatter-ui/verticals/02-message-lifecycle.md). Do not send the placeholder to normal message/reaction controls. A new thread reply may target the retained root timestamp, subject to the usual membership and archive checks.

### `chat.postMessage`

- **Arguments:** required `channel`; `text` or supported `blocks`; optional
  `thread_ts` (parent timestamp). Rich-only messages generate their public text
  fallback from blocks. Attachments remain unsupported.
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
  (text absent/empty without blocks), `invalid_blocks` (unsupported/malformed rich
  content), `invalid_arguments` (malformed/unknown `thread_ts`).
  The latter is an explicit clone validation policy; the current method page
  does not list `thread_not_found` for posting.

### Supported rich blocks

Messages, ordinary drafts and independent New message drafts store nullable JSON
blocks in Postgres. Public live-message projections include `blocks` when present;
deleted placeholders expose neither text nor blocks. Private draft DTOs always
include `blocks: list | null`, and formatting participates in revision equality and
atomic send/consume. Draft text is visible authoring text, not public mrkdwn fallback.

The bounded schema accepts `rich_text` sections, ordered/bullet lists, quote and
preformatted elements; text/link/user/channel/emoji inline elements; bold, italic,
underline, strike and code marks; plain-text `header` blocks with optional source
level 1–3; and `divider`. Optional root `block_id`, list indent/border and supported
inline metadata are validated. JSON-string form blocks are accepted. Limits are
100 root blocks, 1,000 elements per array, 2,000 total nodes and 40,000 string
characters; unknown fields/types, malformed Unicode and unsafe URLs return
`invalid_blocks`. Links allow only HTTP, HTTPS and nonempty mailto destinations.
This is not full Block Kit or complete Slack message support.

Fallback joins top-level content with spaces, retains internal list/quote/code
newlines, and does not invent divider text. Current rich UI verification is
unfinished; these implementation contracts do not establish source acceptance.

### Scheduled-message backend core — partial V2 implementation

- `chat.scheduleMessage` accepts `channel`, integer Unix-seconds `post_at`, and
  the existing bounded post text/blocks/thread payload. It creates a pending row,
  not a live Message or fabricated posted timestamp. The response includes
  `channel`, `scheduled_message_id`, numeric `post_at` and pending message content
  with `type: "delayed_message"`. Malformed time values return `invalid_time`;
  past times return `time_in_past`; times beyond 120 days return `time_too_far`.
  More than 30 pending messages for a channel in a sliding five-minute window
  returns `restricted_too_many`. Unsupported post payload features remain explicit
  errors rather than silently becoming supported by scheduling.
- `chat.scheduledMessages.list` lists only pending **API-origin** rows created
  with the **same authenticated token**. UI-origin helper rows are excluded.
  It supports channel/time filters, finite limits and opaque cursor pagination;
  entries expose `id`, `channel_id`, `post_at`, `date_created` and `text`.
  An inaccessible or invalid channel filter returns `invalid_channel`.
- `chat.deleteScheduledMessage` requires matching channel/public ID/token.
  Unknown, terminal or due-within-60-seconds rows return
  `invalid_scheduled_message_id`. Successful cancellation clears stored content.
  This public restriction does not establish private UI cancellation behavior.
- Internal `chatter.scheduling.advance_clock(session, seconds)` advances the
  persisted world clock and drains due jobs transactionally through the existing
  posting path. No wall clock, background timer or new Slack time-control method
  is used. Clock-first locking serializes creation/cancellation/delivery;
  permanent posting errors mark only the affected job failed and retain its body.
  Token fingerprints are trusted server context, never client-supplied identity
  or response fields.

Private authenticated UI adapters are separate from these public methods:

- `GET /ui/sent` is a read-only, actor-scoped list of the latest live ordinary
  outgoing message per joined channel and main/live-thread context, including
  archived channels. A root with any live same-channel reply occupies its own
  thread context; with only deleted replies it returns to main. Replies require
  an existing same-channel root, including a deleted root with live children.
  Reply authors need not match the root author. Nonmembers receive no candidate
  channel or message details. Each item has `channel_id`, nullable canonical
  `thread_ts`, and the existing private display `message` projection; the response
  also has authoritative `world_time`, `timezone`, and `next_cursor`. The default
  page size is 100, with integer limits 1–999 and an opaque descending keyset cursor;
  exhausted cursors are empty. Invalid pagination returns `invalid_limit` or
  `invalid_cursor`. Pagination is not a snapshot during concurrent changes.
  `world_time` is Unix seconds. The outer context is selected before the house
  message projection: root reply metadata can change between those reads, so
  a root's null/self thread metadata need not match the selected context atomically.
  A child's projected parent remains its context identity.
  Cross-author classification is a tested logical contract, not source-verified:
  source proof remains blocked on task Space 5.
- `GET /ui/scheduled` returns owner-only pending and failed UI rows plus
  authoritative `world_time` and user timezone metadata. Each listed row has a
  boolean `destination_available`, based on current membership and archive state;
  an unavailable destination displays as No destination. Its active linked copy
  supplies the private list's body preview without rewriting the stored delivery
  payload. Failed payloads and linked working copies remain in Scheduled, not
  silently removed or duplicated into ordinary Drafts. Public API listing
  remains pending/API-origin/token-only.
- `/ui/draft-schedule` and `/ui/compose-draft-schedule` atomically consume the
  expected ordinary/compose revision and enqueue. Dates/times are interpreted in
  `User.tz`; nonexistent DST times return `invalid_time`, malformed local inputs
  return `invalid_arguments`, and ambiguous times choose fold0.
- `/ui/scheduled-{edit,update,reschedule,send,cancel,delete}` use queue revisions;
  edit/update/send/cancel additionally protect the persisted compose working-copy
  revision where supplied. Linked copies carry server-owned `scheduled_id`,
  `scheduled_revision` and `thread_ts`, remain outside ordinary Drafts, and cannot
  be sent through generic compose-send. Private cancel has no public 60-second ban.
- Private actions accept pending or failed owner UI rows with the current queue
  revision. Edit clears an unavailable working-copy target and preserves exact
  live edits; a fresh Edit rebases its queue revision only after queue CAS.
  Unavailable targets still reject send/reschedule. Failed past-due Save to a
  valid target keeps its old time and failed state: it does not implicitly send
  or reactivate delivery. Explicit valid future Reschedule reactivates pending
  delivery and clears the old failure error; explicit Send consumes once.
  Editor Send uses the submitted working-copy revision and latest body; row
  Send without that revision retains its existing original-body contract.
  Cancel-to-draft
  preserves UUID and active edits without replacing unrelated drafts. If its
  recovered channel is no longer available, it clears destination, thread and
  group metadata while retaining exact text/blocks as a recipient-free compose
  draft. Requeue can revive only a same-owner UI terminal row, increments its
  revision, and issues a new public ID; pending/foreign/API collisions cannot be
  overwritten. Successful delivery clears queue body copies. Unchanged linked
  edits are consumed; changed edits detach as recoverable ordinary compose drafts.
- Mutations lock the clock before draft/channel mutexes. Conflicts return
  `draft_conflict`/`scheduled_conflict` with the current owned projection; missing
  actionable rows return `scheduled_not_found` (private pending/failed rows are
  actionable; each operation separately validates its target and working copy).

Twenty-one focused backend tests passed, including thread-destination clearing on
returned compose drafts. A pinned live clone SDK probe also passed bounded wire,
pagination, token-isolation and cancellation checks; a separate read verified
UI-origin exclusion. These are clone checks, not live Slack parity.
Frontend scheduling surfaces are implemented
but independently reviewed separately. Documentation-derived wire alignment is
not live-source API/delivery acceptance; DST parity, full UI fidelity and the
remaining V2 capabilities are not accepted.

### `reactions.add`

- **Arguments:** required `channel`, `timestamp` (message timestamp), `name`
  (emoji name without surrounding colons).
- **Response:** `{"ok": true}`.
- **Behavior:** add the authenticated user's reaction to a message or reply.
  Each `(channel, timestamp, user, name)` can exist only once. Update the
  message's reaction `users` and `count` together. Valid names come from the
  world's `emoji` table, not a Python constant. New worlds seed that table with
  Slack's full standard emoji set (`chatter.standard_emoji`: every Unicode 15
  short name, its aliases such as `thumbsup`, and `name::skin-tone-2`..`6`
  variants). Reactions are grouped by name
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
  "name_normalized": "general",
  "context_team_id": "T0000CHAT",
  "created": 1790859600,
  "creator": "U0000ANA",
  "is_channel": true,
  "is_im": false,
  "is_mpim": false,
  "is_private": false,
  "is_archived": false,
  "is_member": true,
  "num_members": 4
}
```

`is_member` is relative to the caller; `num_members` is the number of current
members (always in list, opt-in in info). `is_channel` is true for supported
public/private channels and modern MPIM, and false for IM; `is_mpim` still
separately identifies the group conversation. Channel names
are validated lowercase ASCII, so `name_normalized` equals the persisted name.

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

Users are seeded world objects. `users.list` and `users.info` return the fields
above plus the persisted workspace `team_id`, timezone (`tz`, `tz_label`,
`tz_offset`), and role flags (`is_admin`, `is_owner`, `is_primary_owner`,
`is_restricted`, `is_ultra_restricted`, `is_app_user`). Pending-invitation state
is persisted as `is_invited_user`; its wire key appears only when true, matching
the documented invited-but-not-signed-in user object. Seeded users default to UTC
and ordinary local roles; timezone offsets are persisted rather than adjusted by
wall-clock daylight saving. The `profile` contains persisted `real_name`,
`display_name`, `title`, `phone`, `email`, `status_text`, and `status_emoji`, plus
workspace `team` and derived `real_name_normalized`/`display_name_normalized`.
Normalized fields filter non-Latin alphabetic characters; the original names are
preserved. This follows the documented filtering description, not a claim about
Slack's undisclosed full Unicode normalization algorithm. Empty values are persisted,
not inferred. Seeded display names match usernames; other new fields start empty.
They read the same Postgres
world, including deleted users. `users.list` uses ID-ordered keyset pagination,
the existing 100-item default and 1..999 limit policy, and user-specific opaque
cursors; invalid or unknown cursors return `invalid_cursor`. `users.info` returns
`user_not_found` for an unknown ID; omitted `user` selects the caller as a clone
policy, not a measured Slack default. Authentication follows the existing rules.
User and conversation locales are persisted independently, defaulting to `en-US`
for seeded and newly created rows (including SQL inserts omitting the column).
`include_locale=true` adds the persisted locale at the user object's top level;
it is absent by default and is not added inside `profile`. The same flag applies
to `conversations.info` at `channel.locale`, not the IM's user ID. The clone
accepts JSON booleans and the strings `true`, `false`, `1`, `0`; other values
return `invalid_arguments` (a clone validation policy). Images, scope
checks and the rest of Slack's richer user object are not modeled. `team_id` is
ignored for this single-workspace clone.
These methods are partial, not a claim of full Slack API compatibility.

### Conversation metadata history events

Changed channel names, topics and descriptions, and MPIM names and topics, create
durable system messages in the same world's message table and chronological
history. `channel_name` and `group_name` carry `old_name` and `name` (empty on group
name removal); `channel_topic` and `group_topic` carry `topic` (empty on clearing);
`channel_purpose` carries `purpose`. Each carries `type`, actor `user`, `ts`,
`subtype` and fallback `text`. These use documented metadata-message field shapes.
The modern reference MPIM's wire subtype could not be read because the authorized
bot lacks history scope: `group_name`/`group_topic` are the clone's explicit
representations of observed UI events, not empirically verified modern MPIM wire
subtypes. Fallback text is internal display wording, not a claim of verbatim Slack
wire text. These rows cannot be edited, deleted, reacted to or used as thread
targets through ordinary message operations. The channel-row lock and frozen
clock serialize system/user timestamps; canceled, rejected and no-op metadata
actions create no events. A failed event insertion rolls back the metadata write
(and the user message for an atomic named send).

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
below; see the [historical refinement reports](../../docs/history/chatter-ui/README.md#evidence-layout).
Older-history and thread UI reuse existing methods; deleted-thread display uses the internal routes documented above.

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

### Internal UI group display name

IM/MPIM projections include the Chatter-specific `group_display_name`, empty when
unnamed; it is separate from the canonical name and DM member key.
`POST /ui/group-name` is an authenticated internal operation, not Slack
`conversations.rename`. It accepts `{channel, name, only_if_empty?, expected_name?}`,
requires MPIM membership, and locks the conversation row. Names are trimmed,
limited to 80 characters and reject control/surrogate characters. An empty name
clears it, as observed in Slack; display labels then fall back to participants.
Outsiders receive `channel_not_found`; archived groups reject writes.
`only_if_empty` protects initial naming; `expected_name` compares the current
persisted name under the same lock and returns `name_changed` without writes on
conflict. A changed name adds one durable `group_name` history event; an unchanged
name is a no-op. Member identities and `dm_key` never change.

New message offers optional naming for new or existing unnamed groups, not an
already named target. `POST /ui/group-send` accepts
`{channel, text, name, expected_name}` and atomically writes a validated user
message followed by a naming event. A stale name rejects without posting.
It returns the same `{ok, channel, ts, message}` success shape as a normal post.
Opening/resolving the group is still a separate operation; a failed send may
leave an empty opened group. A lost atomic-send response may have saved both the
name and message: retain the draft, lock retries, and recover by reading state.
Refresh is not part of the write transaction.

### Internal UI private-channel replacement

`POST /ui/replace-private-channel` is an authenticated Chatter UI contract, not a Slack Web API method. It accepts JSON `{ "channel": id, "users": [id, ...] }` and the same Bearer credential as `/ui/bootstrap`. It requires a current member who is also the creator of a non-archived private channel (the supported rename permission); inaccessible private channels return `channel_not_found`. It rejects empty, duplicate, unknown, deleted or already-member invitees. On success `{ok: true, channel: {id, name}, archived: {id, name}}` identifies both channels; modeled validation errors return `{ok: false, error}`, and invalid authentication returns HTTP 401. Other failures are not confirmation of either outcome.

Under the shared name lock and a locked original channel, one transaction checks uniqueness, renames the original to an available `-archived` suffix (numbered on collision, truncating the base to 80 characters), archives it, and creates a fresh private channel with the original name and the union of original members and invitees. It leaves old messages, replies and reactions on the old ID and copies none to the fresh ID. Original-members union is the bounded implementation of the source warning; the source probe did not establish multi-member behavior. The UI requires an extra explicit final confirmation, a deliberate safety difference from the observed source, and does not automatically retry an unknown outcome.

### UI display metadata

The authenticated `/ui/bootstrap` response includes `emoji_names: list[str]`,
reading public names from this world's emoji registry in stable sorted order,
and `world_time: int`, seconds from the persisted frozen world clock. Profiles
combine this timestamp with the user's stored timezone offset to show local time
without depending on the host clock or timezone.
The current user/user-display fields and HTTP-401 auth behavior are preserved;
no tokens, memberships or hidden channel state are exposed. This is UI metadata,
not an invented Slack `emoji.list` method. The frontend validates the additive
field and uses it as the picker authority; generated wire schemas/types remain
deferred.

## Channel management

The registered `conversations.create`, `join`, `leave`, `invite`, `rename`,
`setTopic`, `setPurpose`, `archive`, and `unarchive` methods use the existing
HTTP authentication and errors. They operate on channels, with `setTopic` also
supporting observed MPIM topic editing; other IM/MPIM channel-management calls
remain unsupported. Private conversations remain invisible to nonmembers. Creation adds the caller as a member;
public joins add the caller and repeat joins return an `already_in_channel`
warning. Leaving an unjoined public channel returns `not_in_channel: true`, and
leaving or archiving the seeded general channel is prohibited. Archived channels
reject writes and joins. Unarchive adds the caller; bot unarchive is rejected.

Names use lowercase ASCII letters, numbers, hyphen and underscore (1–80 chars,
not punctuation alone), unique across public, private and archived channels.
Creation and rename serialize name checks; rename requires channel membership and
its creator. Persisted user role metadata does not add administrator/manager
permission overrides. Invites require membership,
accept 1–1000 unique comma-separated users and reject unknown, deleted, existing,
or self invitees atomically. A multi-user failure returns `errors` entries for
all rejected IDs and uses the first error as its top-level error. With
`force=true` and multiple IDs, invalid invitees are skipped. These error/force
details are bounded clone policies; Slack documents
additional invite edge cases. Channel-row locks serialize membership and archive
changes. Topic and purpose accept empty strings and up to 250 characters, and
persist their setter and the frozen world-clock timestamp. `info`, `list` and
mutation channel projections expose matching metadata. MPIM topic changes add a
`group_topic` history event; unchanged topics add no event. Failures leave no writes.
Existing worlds require recreation after this schema change; never discard a world
without its owner's consent.

Official method references: [create](https://docs.slack.dev/reference/methods/conversations.create/),
[join](https://docs.slack.dev/reference/methods/conversations.join/),
[leave](https://docs.slack.dev/reference/methods/conversations.leave/),
[invite](https://docs.slack.dev/reference/methods/conversations.invite/),
[rename](https://docs.slack.dev/reference/methods/conversations.rename/),
[setTopic](https://docs.slack.dev/reference/methods/conversations.setTopic/),
[setPurpose](https://docs.slack.dev/reference/methods/conversations.setPurpose/),
[archive](https://docs.slack.dev/reference/methods/conversations.archive/), and
[unarchive](https://docs.slack.dev/reference/methods/conversations.unarchive/).

## Current implementation limits

These describe unsupported behavior, not approved exclusions from a vertical's requirements.

- OAuth flows, token provisioning/revocation, enterprise organizations,
  workspace administration, Slack Connect and real Slack integration.
- General request-rate limits, retry headers, billing tiers and tier-specific
  history limits, beyond the bounded scheduled-message density restriction above.
- Full Block Kit beyond the bounded rich-text schema, attachments, unfurls, general markdown transformations and notification delivery.
- Channel name addressing; calls use channel IDs.
- Scheduling beyond the bounded implementation above; bot impersonation, message subtypes other than the group metadata events below,
  and realtime events/RTM/socket mode.
- `oldest`, `latest`, time-window/inclusive pagination, full Slack metadata,
  custom emoji management. Only the bounded message/reply reaction removal above
  is supported; file/file-comment targets remain unsupported.
- All unlisted methods and error codes: do not fake enterprise failures.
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
- [users.list](https://docs.slack.dev/reference/methods/users.list/)
- [users.info](https://docs.slack.dev/reference/methods/users.info/)
- [conversations.info](https://docs.slack.dev/reference/methods/conversations.info/)

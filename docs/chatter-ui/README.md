# Chatter UI reconstruction

Chatter recreates a bounded Slack workflow over a deterministic Postgres world. The browser interface and HTTP API must read and write the same application state.

## Vertical completion policy

A vertical is complete only when all its declared requirements are implemented end to end across UI, backend, persistence and public API, including expected API fields and behavior and source fidelity. Validate happy paths, failures and edge cases, persistence after reload, focused regressions and independent acceptance against the requirements and source evidence. Record the evidence and remaining gaps honestly.

**User fidelity clarification:** the goal is transfer: LLM agents trained on this mock should successfully operate the real site. Pixel-perfect appearance is not required. Cosmetic differences and usable overflow are acceptable when recognizable controls, semantic targets, workflow structure, reachability, action reliability and state/outcome semantics transfer. Do not block acceptance on a visual measurement alone; do not waive hidden controls, unreliable actions, wrong destinations/times or unintended writes as cosmetic.

Missing, unsupported or unverified required behavior leaves the vertical unfinished or blocked. Tested paths do not silently redefine its scope, and required work cannot be deferred while calling the vertical done. Only the user may explicitly approve scope exclusions. Features belonging to other verticals remain separate; do not invent their state to satisfy this vertical.

## Whole-replica scope tracker

This is the canonical cross-vertical tracker. V1 retains its existing acceptance
and documented limits; no later vertical inherits that acceptance. Capability
IDs below are required work groups, not claims of full Slack coverage. Survey
each vertical's reference surfaces before implementation, add newly discovered
requirements here, and retain unknown/unavailable behavior as blocked rather
than silently excluding it. Each group requires behavior/state, applicable
public contracts, visual/interaction, and episode-lifecycle checks.

| Vertical | Required capability IDs and observable acceptance | Current status |
| --- | --- | --- |
| 1 Conversations & people | Existing finite checklist and exceptions in [V1 acceptance](verticals/01-acceptance.md#current-closeout); preserve regressions. | verified under recorded V1 scope |
| 2 Message lifecycle & composition | `V2.lifecycle`: author edit/delete, cancel/reject/unknown outcomes, retained threads and reload; `V2.drafts`: save/reopen/list/discard channel, DM, thread and distinct New message recipient drafts without posting; `V2.rich-compose`: formatting, lists/code/links, emoji/mentions, send/edit/render/reload; `V2.scheduling`: create/list/edit/cancel/send at controlled time; `V2.forwarding`: choose authorized destinations, optional comment, cancel/send/reopen; `V2.outgoing`: drafts/scheduled/sent navigation and correct cross-view state. Detailed cases in [V2](verticals/02-message-lifecycle.md). | partial; no V2 acceptance |
| 3 Realtime, unreads & activity | `V3.sync`: multi-client posts/edits/deletes/reactions and reconnect; `V3.read-state`: unread counts, mark read/unread and navigation; `V3.activity`: mentions/replies/reactions, read state and accessible targets; `V3.presence`: observed presence/typing/subscription behavior. | missing; source survey required |
| 4 Files & shared content | `V4.files`: authorized upload/download/preview/delete and permissions; `V4.sharing`: file/message sharing and destination access; `V4.browser`: shared-content lists, filters and navigation; `V4.media`: observed image/document/clip workflows, with unavailable source cases explicit. | missing; source survey required |
| 5 Search & navigation | `V5.search`: messages/files/people/conversations and filters/paging/access; `V5.results`: open result and surrounding history/thread; `V5.navigation`: quick switch, history, deep links and keyboard; `V5.discovery`: observed browse/filter/empty/rejected paths. | partial navigation only; source survey required |
| 6 Saved items, pins & reminders | `V6.saved`: save/list/remove/complete and reload; `V6.pins`: pin/list/unpin and shared permissions; `V6.reminders`: create/list/edit/cancel/fire under controlled time; `V6.cross-view`: deleted/inaccessible targets, notification and navigation effects. | missing; source survey required |
| 7 Identity & preferences | `V7.profile`: edit self profile/status and read-only other identities; `V7.status`: presence/DND/status expiry with controlled time; `V7.preferences`: observed appearance/composer/notification/locale settings and persistence; `V7.authorization`: identity-specific visibility and rejected unauthorized changes. | partial read-only profiles; source survey required |
| 8 Apps & platform compatibility | `V8.apps`: dedicated test apps, app identity/scopes and observed app interactions; `V8.contracts`: required official SDK/wire contracts, validation/errors/pagination; `V8.events`: supported integrations/event delivery and failures; `V8.environment`: shared UI/API state, deterministic clock/jobs/reset/isolation and adversarial grader checks. Inventory workspace/platform surfaces and keep unobserved requirements open. | partial environment foundation; source survey required |

## Scoped execution queue

This decomposes the required capabilities above; it does not replace their scope,
acceptance records or evidence. These are work orders, not new completion claims.
V1 stays accepted under its recorded scope and exception. Existing V2 work must
be inspected and repaired, not rebuilt. V3–V8 tasks are provisional until their
reference surveys expose the actual requirements; discoveries add tasks rather
than becoming implicit exclusions. No implementation is authorized by this plan.

### Task contract and execution rules

- Pick one task ID. Inspect its existing implementation and evidence first; skip
  already-satisfied work and verify only what is stale or affected.
- **Reference:** reuse saved observations, supplement only missing cases in an
  authorized source session. Record exact steps, expected results and relevant
  states before implementation. Inaccessible behavior is BLOCKED, not guessed.
- **Implement:** one owner integrates shared-code changes across UI, backend,
  persistence and applicable public API. Parallel writers need disjoint ownership
  and an agreed interface. Do not invent public methods for private UI operations.
- **Verify:** use fresh independent reviewers for a new capability, with the saved
  reference and acceptance cases, not the implementer's full conversation. Split
  behavior, persistence/access/API and visual/keyboard review when useful; do not
  create three agents automatically for every small fix.
- Identify the exact dirty-tree snapshot and deployed runtime used for each check.
  Freeze that runtime during the review batch; isolate reviewer fixtures/sessions.
  A repair invalidates affected evidence, not every unrelated passing case.
- Every task's done check includes applicable rejection/unknown outcomes, no
  unintended writes, reload persistence, identity/access/world isolation and
  visual/keyboard fidelity. Apply only relevant checks and explain omissions.
- Preserve the user's existing policy: no new or executed frontend test suites,
  lint, typecheck or build without authorization. Use visual/interactive frontend
  verification and focused backend/API checks; retain existing test files.
- Agree a time/spend ceiling before unattended execution. After two unsuccessful
  repairs of the same reproduced blocker, stop that repair loop, reconcile the
  actual code/runtime and diagnose the cause before choosing another approach.
  Budget exhaustion means unfinished, never weaker acceptance.
- Update this tracker and the existing vertical receipt only. Store raw/private
  evidence under `.local/chatter-ui/verticals/`. Do not create duplicate trackers,
  collect credentials, reset unrelated worlds or restart unowned services.
- A task ends VERIFIED, FAILED or BLOCKED with evidence and the next action.
  A vertical closes only when all its requirements—not just these initial tasks—
  pass independent acceptance. Proceed in vertical order unless the user changes
  it; fix prerequisite foundations early only when the active task needs them.

### V1 — Conversations & people: preserve, do not reopen wholesale

Source of truth: [accepted V1 checklist](verticals/01-acceptance.md#current-closeout).
These are conditional regression tasks, not a new V1 implementation backlog. Run
only the rows affected by later changes; preserve the approved evidence exception.

| Task | Bounded outcome | Done check / trigger |
| --- | --- | --- |
| `V1-P01` | Preserve channel/DM/group navigation and recipient previews. | After routing/composer changes, switching and canceling preview retain the right history and drafts; preview creates no conversation. |
| `V1-P02` | Preserve exact-target, once-only sends. | After send-state changes, delayed responses/navigation do not post into another target or resend an unknown write. |
| `V1-P03` | Preserve conversation membership and metadata. | After conversation-model changes, join/leave, names/topics and archive state retain their accepted authorization and reload behavior. |
| `V1-P04` | Preserve People/profile privacy and identity projections. | After user/profile/API changes, directory/profile links expose no inaccessible conversations or private fields; retain the accepted public contracts. |

### V2 — Message lifecycle & composition: finish current work

Use the [existing V2 cases and receipts](verticals/02-message-lifecycle.md).
Immediate order: `V2-01` → `V2-02` → remaining scheduling tasks. Then close the
other partial capabilities and forwarding before whole-V2 acceptance. This does
not establish that the historical bugs still reproduce on the current runtime.

| Task | Bounded outcome | Done check / dependency |
| --- | --- | --- |
| `V2-01` | **VERIFIED 2026-11-08:** open and use the custom scheduling calendar without a crash; existing guard required no new repair. | Fresh independent native interaction on frozen `bba2b461…`: actual crash path, month/year navigation, date selection/reopen, Escape/focus, cancel, saved draft reload, desktop/narrow and no mutation requests beyond draft saves passed. Minor chevron/grid differences remain recorded; no whole-modal pixel claim. [Receipt](verticals/02-message-lifecycle.md#queue-continuation--2026-11-08). |
| `V2-02` | **VERIFIED 2026-11-08:** recover an edited scheduled message into drafts. | Fresh UI and exact HTTP/SQL checks passed latest-rich same-UUID recovery/reload/requeue, no ghost, unchanged messages and stale/foreign/world rejection. Lost-response refresh defect and subsequently found read-race/error/Send-disabled gaps were repaired and independently rechecked on final frozen `1f8dd87b…`; original failures retained. [Receipt](verticals/02-message-lifecycle.md#queue-continuation--2026-11-08). |
| `V2-03` | **VERIFIED 2026-11-08:** schedule one channel message from a saved draft. | Fresh saved-rich/reload, confirmed and lost-response submission, rejection recovery, disabled uncertain actions, no-resubmit and cross-target held-response checks passed on frozen `13a9fdb0…`. Initial ordinary Send appearance failure retained and first repair independently passed. Depends on 01. [Receipt](verticals/02-message-lifecycle.md#queue-continuation--2026-11-08). |
| `V2-04` | **VERIFIED 2026-11-08:** bounded self-DM / thread children. | Both observed-target children passed; original thread uncertain-Send failure repaired and first targeted recheck passed. Depends on 03. No unobserved human/group-DM parity claim. |
| `V2-04-DM` | **VERIFIED 2026-11-08:** saved self-DM scheduling. | Fresh native saved-rich/reload, exact one DM/author/time/body/blocks item, selective clear, unrelated draft preservation, edit/cancel/recovered same UUID passed. Shared current hook rejection/unknown evidence reused narrowly; no human/group-DM or full pixel claim. |
| `V2-04-T` | **VERIFIED 2026-11-08:** saved reply scheduling with retained parent. | Rich reload, exact parent/queue, independent ordinary draft, same-UUID cancel/requeue and reroute clearing parent passed. Unknown-state Send repair passed native disabled/Enter-zero-write recheck; focused backend reroute case passed. Final frozen `e2bd52af…`. |
| `V2-05` | **VERIFIED 2026-11-08:** reopen/edit/reschedule with cancellation and stale-client safety. | Current content/time persistence passes reused; fresh native Cancel/Escape, unsaved-buffer isolation and two-client stale Save/reload/no-auto-retry passed on frozen `e2bd52af…`. No application repair needed. Depends on 03. |
| `V2-06` | **VERIFIED 2026-11-08:** Delete / Send Now with state reconciliation. | Fresh native confirmations/cancel, delete/stale rejection, exactly-one rich Send Now, committed-response-loss recovery and working-copy consume/detach passed. Visibility/focus and navigation/read-error fixes independently rechecked, including detached-draft recovery alongside unsaved local text. Final frozen `c34579b4…`; prior failures retained. Depends on 03. |
| `V2-07` | **VERIFIED 2026-11-08:** bounded source-observed due delivery. | Native channel/self-DM/thread: no posts before due, one exact author/target/parent/rich post each at due, changed/unchanged edit contracts, preserved control draft, reload and repeated processing passed. Independent 4-case backend and two-world probe passed. Targeted stale due Send Now caused no duplicate/resurrection; refresh recovered. Final `c34579b4…`; source fixture/owned runtime world cleaned. In-place realtime removal remains an explicit V3-01/V2-16 gap, not a full-parity claim. |
| `V2-08` | **PARTIAL:** required source-reference gates remain. | [Child inventory](verticals/02-message-lifecycle.md#v2-08--child-inventory-referencecontract-gates-fixed-before-changes) separates observed menu/past-selection UI from clone time/rate/timezone/DST/access contracts and blocked source gaps. One child at a time; no guessed source API parity or V2-09 advancement. |
| `V2-08-M` | **VERIFIED:** Sunday duplicate quick choice removed. | Original failure retained. Fresh independent Sunday2/Saturday3 choices, keyboard/Escape focus, custom cancel/narrow usability and exact rich quick-choice UTC queues/reload passed. Parent confirmed14 messages unchanged, controls preserved, only own scrubbed tombstones and all53 hashes. Frozen `8a9f1ed0…`; backend unchanged. |
| `V2-08-M2` | **VERIFIED_BOUNDED_TRANSFER:** recent custom scheduling. | Source-backed absolute datetime, custom-only replacement, deletion/reload retention, chronological order and observed expiry; 58 backend checks plus independent native exact rich queue/reload cases. A traced mid-gesture layout shift lost clicks; minimal scrollbar-gutter reservation passed fresh native 390/888 regression on frozen I `17dcfc8a…`. Original failures, BODY focus and source-scope limits retained. Parent confirmed 53/51 hashes, unchanged 14-message baseline and exact owned-runtime cleanup. |
| `V2-08-Z` | **VERIFIED bounded clone contract:** account-zone scheduling. | No app change. Native NY Dec1 10:11 saved15:11UTC; browser-zone change kept the label/row, owned account Tokyo showedDec2 00:11 with identical full row. Exact rich draft/queue/reload checks,47 backend checks and parent canonical14Message/control/hash/cleanup audit passed. Source setting/API/DST parity unclaimed. |
| `V2-08-DG` | **VERIFIED bounded clone contract:** nonexistent DST time and safe correction. | Gap returns invalid_time without saved-state changes; corrected time saves exact rich07:30UTC row. Unknown transport and post-success refresh failures remain blocked.39 backend checks, focused unit, targeted native/static reviews and parent canonical baseline/hash/control audit passed. Original failures retained; source DST parity unclaimed. |
| `V2-08-DF` | **VERIFIED bounded clone contract:** ambiguous time uses first fold. | Native rich Nov7 2027 01:30NY saved05:30UTC, not06:30UTC; exact full row survived reload.41 backend checks and parent hash/baseline/control/cleanup audit passed; no app change. Source fold policy unclaimed. |
| `V2-08-P` | **VERIFIED:** bounded observed past-selection prevention. | Four future Today options, disabled earlier dates/month, typed1AM+Enter not applied, blur restores11PM with enabled Schedule/no false error; rich Cancel/reload/draft reopen preserved. Queue0, complete14Message snapshot/control unchanged, all53 final hashes match. No true-past submission or source filtering/Date-field parity claim. |
| `V2-09` | Edit and delete existing own messages safely. | Channel/root/reply edit, cancel, rejection, deletion and retained-thread counts pass current rich-content and reload checks; stale reads cannot restore deleted content. Reuse lifecycle implementation. |
| `V2-10` | Close ordinary channel/DM/thread draft persistence. | Save → navigate → reload → reopen each target; clear/discard never posts and successful send clears only its own draft. Recover from save/send failures without overwriting newer content. |
| `V2-11` | Close distinct New message drafts. | Recipient-only and body-bearing drafts restore without creating conversations; same-target drafts coexist; send/discard consumes only the selected draft. Reference missing group-name cases rather than redoing accepted V1 behavior. |
| `V2-12` | Close rich-text editing interactions. | Recheck recorded selection/Undo/Redo, block transforms, links, mentions, emoji and keyboard gaps against saved cases; add separate child tasks for unresolved IME/paste/emoji behaviors before claiming completion. |
| `V2-13` | Close rich content through send/edit/reload. | Each observed content form survives draft → send → render → edit/cancel/save → reload in channel/DM/thread, with safe URLs and the documented public projection. Depends on 09–12. |
| `V2-14` | Forward one message to one authorized destination. | First capture the missing source reference; choose destination/comment, cancel with no writes, then forward once with observed attribution and reload behavior. |
| `V2-15` | Close forwarding destination/access variants. | Add source-observed multi-target cases if present; reject inaccessible destinations without leakage or partial unintended sends; reconcile lost responses without duplicate forwarding. Depends on 14. |
| `V2-16` | Close Drafts/Scheduled/Sent navigation. | Authoritative per-user counts, order, empty states, list selection and target links stay consistent across send/edit/discard transitions, reload, keyboard and narrow layouts. Depends on draft/scheduling tasks and source survey of Sent. |
| `V2-A` | Independently accept the whole message lifecycle vertical. | Reconcile every V2 checklist case and discovered requirement; resolve all blocking findings and affected V1 regressions on the identified final snapshot. No historical test receipt substitutes for current acceptance. |

### V3 — Realtime, unreads & activity

| Task | Bounded outcome | Done check / dependency |
| --- | --- | --- |
| `V3-R` | Survey realtime/read/activity reference states. | Use approved identities to capture two-client changes, reconnect, unread boundaries, activity and presence/typing; enumerate unavailable cases and public contracts. |
| `V3-01` | Receive a new channel message in another client. | Same-world authorized clients converge without reload or duplicates; another world/private outsider receives nothing. Depends on R. |
| `V3-02` | Receive edits, deletions, replies and reactions. | Apply one mutation type at a time; timeline/thread/counts converge without reviving deleted content or resetting a draft. Depends on 01. |
| `V3-03` | Recover updates after disconnect/reconnect. | Disconnect B, mutate in A, reconnect B; missed changes reconcile once, ordering is stable and drafts/selection survive. Depends on 02. |
| `V3-04` | Maintain unread markers/counts. | Arrivals while elsewhere update the correct conversation; opening/reading advances the observed boundary and survives reload without clearing another identity's state. Depends on 01. |
| `V3-05` | Mark a conversation read or unread explicitly. | Menu/keyboard operation updates boundary, sidebar and other same-user clients; rejected writes preserve recoverable state. Depends on 04. |
| `V3-06` | Open and acknowledge activity. | Mentions/replies/reactions create the observed entries; filters, read/unread and target/thread navigation remain correct after source edit/delete or lost access. Depends on 02/04. |
| `V3-07` | Show observed presence and typing states. | Authorized subscriptions, start/stop/expiry and reconnect behave as observed; ephemeral typing does not become fake persisted history. Depends on R/03. |
| `V3-A` | Accept realtime/read/activity together. | Exercise a two-client workflow with reconnect, unread/activity transitions and access loss; all discovered cases and affected V1/V2 paths pass. |

### V4 — Files & shared content

| Task | Bounded outcome | Done check / dependency |
| --- | --- | --- |
| `V4-R` | Survey file/media workflows and contracts. | Capture upload, pending/cancel/failure, preview/download/share/delete, lists and observed media types; enumerate size/type/access limits and missing source cases. |
| `V4-01` | Attach and send one file to a channel. | Pending attachment is not a posted message; cancel leaves no visible orphan; successful send persists one accessible attachment after reload. Depends on R. |
| `V4-02` | Handle failed uploads and attachment removal. | Interrupted/rejected uploads keep recoverable composition; removing one attachment preserves others and text; no unsafe automatic resend after unknown outcomes. Depends on 01. |
| `V4-03` | Preview and download an authorized file. | Image/document fixture opens and downloads intact with correct metadata; direct URL/API access rejects unauthorized users and worlds. Depends on 01. |
| `V4-04` | Attach files to a DM and a thread. | Correct destination, retained parent/thread links and reload behavior; no leakage between drafts or targets. Depends on 01–03; split surfaces if contracts differ. |
| `V4-05` | Share an existing file to an allowed destination. | Source-observed commentary/attribution/access behavior persists; cancellation writes nothing; outsiders cannot use sharing to acquire unauthorized content. Depends on 03. |
| `V4-06` | Delete a file with the observed permissions. | Cancel preserves it; confirmed deletion reconciles message/list/preview/download state and existing shared references after reload. Depends on 03/05. |
| `V4-07` | Browse shared content and observed media variants. | Lists/filter/paging/open show only accessible items; split each observed image/document/clip-specific workflow into its own reference-backed child task. Depends on 03–06. |
| `V4-A` | Accept complete file lifecycle and access. | Upload → send → preview/download → share → delete plus failures/access/reset pass across the required surfaces; no unavailable media requirement disappears. |

### V5 — Search & navigation

| Task | Bounded outcome | Done check / dependency |
| --- | --- | --- |
| `V5-R` | Survey search, discovery and navigation. | Capture supported result types/operators/filters, paging, quick switch, history, deep links and keyboard behavior; inventory existing partial navigation. |
| `V5-01` | Search accessible message text. | Known channel/DM/thread fixtures produce correct matching results and empty states; private/world-isolated content never leaks. Depends on R. |
| `V5-02` | Apply observed message-search filters and paging. | Query/filter combinations and page transitions neither skip nor duplicate results; malformed/unsupported queries use the observed error behavior. Depends on 01. |
| `V5-03` | Search files, people and conversations. | Implement each observed result type as a separate child task; correct labels, filtering, access and empty states; reuse V1 directory/V4 file behavior. Depends on R and V4 for files. |
| `V5-04` | Open a result in its surrounding context. | Navigate to the exact message/thread/file, load older context if needed, and handle edited/deleted/inaccessible targets without showing the wrong item. Depends on 01/03. |
| `V5-05` | Quick-switch with keyboard and restore history. | Search/select destination, Escape cancels, focus returns correctly; Back/Forward restores observed selection/context without losing drafts. Depends on R; preserve V1 navigation. |
| `V5-06` | Open/copy deep links and browse discoveries. | Fresh-load valid links resolve exact targets; invalid/private links fail safely; each newly observed browse/filter surface gets a bounded child task. Depends on 04/05. |
| `V5-A` | Accept search-to-context navigation. | Every observed result type and navigation route passes current access, paging, keyboard, reload and stale-target checks. |

### V6 — Saved items, pins & reminders

| Task | Bounded outcome | Done check / dependency |
| --- | --- | --- |
| `V6-R` | Survey save/pin/reminder workflows. | Capture personal versus shared scope, list/complete/remove states, reminder forms/delivery and deleted/inaccessible-target behavior; identify applicable public contracts. |
| `V6-01` | Save a message and reopen it from the saved list. | Save is personal, durable and idempotent; list link reaches the exact channel/thread target without leaking inaccessible content. Depends on R. |
| `V6-02` | Complete, reopen and remove a saved item. | Observed filters/order/counts update across clients/reload; transitions do not mutate the underlying message. Depends on 01. |
| `V6-03` | Pin and unpin a message in a conversation. | Authorized users see the shared pin list; permission failures/cancel preserve state, and reopen/reload resolves exact targets. Depends on R. |
| `V6-04` | Create and list a reminder. | Observe supported target/time forms; save once with correct owner/time and reload; invalid time/target does not create partial state. Depends on R; reuse clock infrastructure, not scheduling UI assumptions. |
| `V6-05` | Edit/cancel a reminder and deliver it once. | Separate edit/cancel and due-delivery child tasks; controlled time never fires early or twice; canceled reminders stay canceled. Depends on 04. |
| `V6-06` | Reconcile saved/pinned/reminder targets after change. | Edit/delete/access loss produces observed list/notification/link behavior without stale private content or broken navigation. Depends on 02/03/05 and V3 notifications. |
| `V6-A` | Accept personal/shared/time-based item lifecycle. | All observed saved, pin and reminder cases pass ownership, cross-view, controlled-time and reload checks. |

### V7 — Identity & preferences

| Task | Bounded outcome | Done check / dependency |
| --- | --- | --- |
| `V7-R` | Survey profile/status/preference controls. | Inventory editable fields, presence/DND/status expiry and appearance/composer/notification/locale settings; separate unsupported source controls from verified behavior. |
| `V7-01` | Edit the signed-in user's profile. | Validate each observed field, cancel/save/reload and update relevant identity displays; another user's profile stays read-only. Depends on R; preserve V1 fields/privacy. |
| `V7-02` | Set, clear and expire a status. | Text/emoji/expiry survive reload and update other authorized views; controlled time clears at the observed boundary. Depends on 01. |
| `V7-03` | Change presence and DND state. | Explicit state, expiry and observed notification effects persist appropriately; another identity cannot change them. Depends on R and V3 presence/activity. |
| `V7-04` | Persist appearance preferences. | Observed theme/density controls apply across current surfaces and reload; matched reference captures and keyboard controls remain usable. Depends on R. |
| `V7-05` | Persist composer preferences. | Each observed setting is a child task with a named behavior check; it changes the intended send/edit controls without draft loss or cross-user leakage. Depends on R and V2. |
| `V7-06` | Persist notification and locale/timezone preferences. | Split notification and locale/timezone tasks; verify each observed effect, identity isolation and scheduling/reminder display boundaries without changing stored instants accidentally. Depends on V2/V3/V6. |
| `V7-A` | Accept identity/preferences across surfaces. | Profile/status/settings round-trip through UI and applicable API; unauthorized changes fail and affected presence, composition and time-based flows still pass. |

### V8 — Apps & platform compatibility

Public contracts and deterministic environment checks are prerequisites of each
earlier capability, not work to postpone entirely until V8. This vertical closes
remaining app/integration scope and performs the whole-replica compatibility audit.

| Task | Bounded outcome | Done check / dependency |
| --- | --- | --- |
| `V8-R` | Inventory authorized app/platform surfaces. | Map observed app interactions and required official SDK methods/events/scopes to existing implementations and owning verticals; unknown requirements stay open. |
| `V8-01` | Exercise a dedicated test-app identity and scopes. | Correct app/user attribution; permitted calls work and denied scopes fail without private disclosure. No production app/security changes. Depends on R and authorization for the specific setup. |
| `V8-02` | Complete one observed app interaction at a time. | Instantiate a separate child task per observed app surface/action; verify its UI → handler → persisted result → reload and rejected/canceled states. Depends on 01. |
| `V8-03` | Reconcile required official SDK/wire contracts. | One child task per missing method or related contract family; verify arguments/defaults, object fields, errors, auth and paging through a real client. Route feature semantics back to their owner, not duplicate implementations. Depends on R. |
| `V8-04` | Deliver supported integration events. | Separate subscription/auth, delivery and failure/retry child tasks; correct payload/recipient/order under documented guarantees, no fabricated source delivery semantics or cross-world leakage. Depends on R/01 and V3. |
| `V8-05` | Prove shared UI/API authoritative state. | API-authored mutations appear correctly in UI and UI-authored mutations read correctly through SDK; private UI adapters remain distinct from public contracts. Depends on relevant earlier verticals. |
| `V8-06` | Prove deterministic clock/jobs/reset isolation. | Same seed/actions produce equivalent observable state; owned reset clears episode data/jobs, old credentials and stale clients cannot reach a new episode, another world is unchanged. Implement prerequisite repairs earlier when required. |
| `V8-07` | Run cross-vertical adversarial episodes. | Use declared end-to-end scenarios spanning access changes, stale clients, lost responses and reset; split each failure into a bounded owner task with reproducible evidence. Depends on V1–V7 and 01–06. |
| `V8-A` | Accept the complete declared replica scope. | Every vertical has current independent acceptance; no unexplained missing/blocked requirement, stale API projection or undisclosed fidelity gap remains. Only the user may approve exclusions. |

### Live worklog — current continuation

**Current continuation:** 120-minute ceiling approved (04:11–06:11 IST). `V2-01`–`V2-07` are VERIFIED under recorded bounded cases. Source due evidence and independent clone acceptance are complete; owned runtime/world cleaned. Proceeding to V2-08's scheduling edges, using saved reference and explicit clone contracts without claiming unobserved source parity. V2 remains partial.

Updated as work progresses; detailed acceptance evidence remains in the existing V2 receipt.

| Time | Task | Progress / result | Next step |
| --- | --- | --- | --- |
| 2026-11-08 02:10 IST | `V2-01` | IN PROGRESS. Read canonical queue and V2 receipt; inspected current calendar and preserved all existing dirty changes. User approved a 120-minute unattended ceiling. | Reconcile saved failure/repair evidence before changing code. |
| 2026-11-08 02:19 IST | `V2-01` | Exact acceptance cases recorded in V2 receipt. Historical crash guard already exists; no rebuild or application edit. Launched a new isolated world on owned ports **5310/8890**, leaving all prior services untouched. Frozen application snapshot `bba2b4616dcc9e8870093974e2be92a66e439c0c7d175c1f900df19083d46056`; fresh independent reviewer is exercising saved calendar, persistence, visual and keyboard cases. | Await independent result; repair only reproduced defects. Raw runtime/evidence: `.local/chatter-ui/verticals/02-message-lifecycle/queue-20261108/`. |

| 2026-11-08 02:23 IST | `V2-01` | **VERIFIED**, bounded calendar task. Fresh independent review passed crash-path opening, month/year/date interaction, Escape/focus, Cancel/Close, draft reload and 390px fit. No new application repair needed. No post/schedule requests observed; authoritative database-wide queue audit was not performed. Minor visual differences retained, not whole-modal pixel acceptance. | Start `V2-02` against the same frozen runtime; define exact recovery cases and inspect existing implementation first. |

| 2026-11-08 02:25 IST | `V2-02` | IN PROGRESS. Inspected shared hook, private adapter and existing regression cases; previous recovery fixes are present. Exact acceptance is recorded before review. Fresh independent UI reviewer is reproducing the saved sequence in #engineering; separate persistence/access reviewer is checking the frozen modules in disposable backend test worlds. No application changes or frontend suites/checks. | Reconcile both results on the same snapshot; unresolved cases remain explicit. |

| 2026-11-08 02:30 IST | `V2-02` | Six existing focused backend checks passed against frozen modules. Reviewer correctly left exact rich saved-edit/tombstone recovery chain unproven by those tests; a narrow independent HTTP/SQL probe is closing that specific gap in disposable worlds. UI sequence review continues. No production repair justified yet. | Require both exact state-chain evidence and UI result before changing task status. |

| 2026-11-08 02:34 IST | `V2-02` | **FAILED targeted unknown-outcome check.** Main UI/state chain passed, including rich recovery and same-UUID requeue; exact backend probe also passed stale/foreign/world rejection and unchanged Message snapshots. A committed cancellation with a lost response exposed stale Drafts state: instructed Refresh Scheduled removed the queue row but showed Drafts (0) until full reload. | Repair read-only refresh to reconcile recovered drafts without overwriting pending/newer local edits; then targeted independent recheck. First repair attempt only; no broader queue expansion. |

| 2026-11-08 02:36 IST | `V2-02` | Repair attempt 1 deployed: explicit Scheduled recovery now also reads/merges authoritative compose drafts, guarding pending edits and older revisions. Only `useComposeDrafts.ts`, `Drafts.tsx`, and `Scheduling.tsx` changed; backend unchanged. New frozen snapshot `36d2e0965c363cf4a3290549b9d612f54b9e57e35e433e8a8e8db8fafd84a72b`. | Original reviewer is rechecking only the reproduced failure/read-error safety; fresh code reviewer checks merge/race safety. |

| 2026-11-08 02:39 IST | `V2-02` | Independent code review caught two repair-edge risks: a delayed read could clear a newer unknown-send error, and a partial refresh failure could hide Retry. Added request-start state guards and a persistent combined-refresh error in the working tree. Review runtime remains frozen on attempt 1 until its interactive batch closes. | Deploy only after reviewer cleanup, then targeted rechecks of the recovery and guard/error cases; do not count static concerns as reproduced runtime failures. |

| 2026-11-08 02:42 IST | `V2-02` | Original reproduced failure **passed repair-1 recheck**: explicit refresh, without page reload, recovered exactly one latest rich same-UUID draft; failed draft reads retained the warning/retry. Read-race/error safety refinements are now frozen at `426bd7af8dcaa7b85adcde44454d6299641cbafabdbbd59b659ff2156c8a2216`, with targeted independent static/interactive rechecks running. No second unsuccessful repair of the original failure occurred. | Close only after final safety results; then advance to `V2-03`. |

| 2026-11-08 02:46 IST | `V2-02` | Final safety rechecks passed: partial read failures retain Retry, and delayed draft-list responses preserve newer unknown-send warnings and typing. Independent code reviewer cleared both earlier safety findings. One targeted no-network resend-guard check remains because Send appeared enabled; a request sentinel will prevent any duplicate post while checking the real handler. | Finish that guard check; record enabled-button visual limitation separately, then close or repair based on evidence. |

| 2026-11-08 02:49 IST | `V2-02` | Enter-key unknown-send guard passed with zero attempted requests, but native Send still looked enabled: retained as a new **FAILED appearance case**, not waived. Added explicit send-disabled wiring in `App.tsx`/`ChannelView.tsx` while keeping recovery text editable. Frozen snapshot `1f8dd87b723db71734116469311ba37c00a93a4ff958765f27ef5709e2accda1`; targeted UI/code rechecks running. | Require disabled appearance and guarded keyboard/no-write evidence; do not rerun unrelated passes. |

| 2026-11-08 02:52 IST | `V2-02` | **VERIFIED.** Final targeted native recheck passed disabled Send/accessibility, editable recovery text and zero attempted requests on Enter; independent code review also passed. All 53 frozen files rehashed unchanged. Original failures and each targeted pass retained in V2 receipt/raw evidence. | Continue automatically to `V2-03`: saved ordinary-channel draft scheduling, rejection and uncertain-submit behavior. |

| 2026-11-08 02:55 IST | `V2-03` | IN PROGRESS. Inspected saved source menu/list, ordinary schedule caller and atomic adapter’s existing checks. Defined exact saved-draft/rejection/committed-response-loss cases. Fresh independent reviewer now checks #general on final frozen `1f8dd87b…`; no new code presumed necessary. | Close only the saved-channel task; keep DM/thread, queue actions and due delivery separate. |

| 2026-11-08 03:01 IST | `V2-03` | **FAILED safety appearance case:** after committed schedule/response loss, ordinary Send stayed enabled-looking and added a misleading warning, although guards prevented a post. Saved rich-draft/reload/one correct queue, rejection recovery and no resubmit passed; one focused backend rejection case passed. One-line repair now connects ordinary draft errors to the existing shared Send-disabled guard. Frozen `13a9fdb0…`; targeted recheck also covers still-unverified confirmed response and cross-target late response. | Require all bounded cases before moving to DM/thread. |

| 2026-11-08 03:06 IST | `V2-03` | **VERIFIED.** First repair passed unknown-state disabled controls/zero requests; confirmed rich scheduling and held-response cross-target preservation also passed. All 53 frozen files rehashed unchanged. Reviewer removed only owned fixtures/session; no posts. | Continue to `V2-04`, explicitly separating DM and thread acceptance where metadata differs. |

| 2026-11-08 03:08 IST | `V2-04` | IN PROGRESS, split into independent self-DM and retained-parent thread children because their contracts differ. Exact cases use saved supplemental reference; fresh reviewers have disjoint sessions/fixtures (#engineering/self-DM versus #general/thread). No implementation presumed necessary and no source access repeated. | Verify both children on frozen `13a9fdb0…`; keep unseen human/group-DM parity and full vertical acceptance unclaimed. |

| 2026-11-08 03:10 IST | `V2-04-T` | Static caller inspection found the separate thread renderer lacks the same uncertain-state Send gate. Prepared minimal App/ThreadView wiring in the working tree, **not deployed**; both reviewers still use frozen `13a9fdb0…`. | Finish baseline batch/cleanup before deploying; independently recheck the distinct thread controls rather than infer a pass from ordinary composer results. |

| 2026-11-08 03:23 IST | `V2-04` | Self-DM child **VERIFIED**. Thread baseline passed rich saved reply/reload, exact parent/queue, same-UUID cancel/requeue and reroute metadata clearing, but **FAILED** enabled Send reply after unknown schedule. First thread-renderer repair deployed only after both reviewers cleaned/closed; frozen `e2bd52af…`. | Targeted thread disabled/Enter check plus one focused backend reroute case; no broad repeats. About 47 minutes remain in the agreed ceiling. |

| 2026-11-08 03:27 IST | `V2-04` | **VERIFIED**, both bounded children. Thread first repair passed actual lost-response native disabled/Enter-zero-write checks; focused backend reroute test and independent static review passed. All 53 frozen files rehashed unchanged; all owned fixtures/sessions cleaned. | Continue to `V2-05`, reusing existing edit/reschedule passes and checking only missing cancellation/stale cases. |

| 2026-11-08 03:29 IST | `V2-05` | IN PROGRESS. Existing current rich edit/time persistence and backend stale-revision evidence are reused. Fresh reviewer checks only missing reschedule cancellation, unsaved edit isolation and a native two-client stale Save on frozen `e2bd52af…`. No new code presumed necessary. | Finish exact missing cases before `V2-06`; about 40 minutes remain in the agreed ceiling. |

| 2026-11-08 03:33 IST | `V2-05` | Fresh reschedule Cancel/Escape and unsaved content-edit isolation passed. Two-client stale Save remains **BLOCKED/unverified** because the reviewer waited for a nonexistent “Saved” label, not because an app defect reproduced. | Targeted continuation now uses the actual read-only working-buffer revision/text to establish settling; no code repair or broad repeat. |

| 2026-11-08 03:37 IST | `V2-05` | **VERIFIED**, no app repair. Two-client targeted continuation passed visible stale rejection, retained local buffer, unchanged newer queue/revision through reload and one update attempt/no auto-retry. Prior cancellation passes reused, both sessions/fixtures cleaned. | Continue to `V2-06` native Delete / Send Now confirmations and uncertain/stale outcomes. |

| 2026-11-08 03:45 IST | `V2-06` | **FAILED documented changed-buffer recovery case:** confirmed Send Now posts the original once and server detaches the newer buffer, but Drafts showed (0) until reload. Native distinct confirmations/cancel/stale-Send rejection passed; delete focus ring also missing. First repair now refreshes both authoritative queue+drafts after successful actions and makes focused Delete visible using the existing focus color. Frozen `6a3378b2…`. | Targeted UI/code rechecks plus missing committed-response-loss/unchanged-buffer cases; about 25 minutes remain. |

| 2026-11-08 03:51 IST | `V2-06` | Original first repair **passed** immediate latest-buffer recovery, exact original rich post, committed-response-loss/no retry, unchanged-buffer consumption and visible focused Delete. Static review found a separate unmount/read-error ownership risk; refresh errors now live in the surviving compose hook, and Retry performs guarded reads without resetting local drafts. Frozen `c34579b4…`; final targeted static/interactive rechecks running. | Finish the safety recheck, then reference-first `V2-07` only if authorized evidence and remaining time permit. About 19 minutes remain; no weaker acceptance at the ceiling. |

| 2026-11-08 03:56 IST | `V2-06` | Static read-error ownership fix passed; native unmount/failure/Retry preserved newer autosaved text and the queue. Reviewer correctly marked **still-unsaved** local text and detached-draft Retry as unproven, not silently passed. | One final bounded fault check targets those gaps on unchanged `c34579b4…`; remaining time is reserved for honest status/evidence and owned-service cleanup before the 120-minute ceiling. |

| 2026-11-08 04:00 IST | `V2-06` | A genuinely **unsaved** local draft now passed failed-read/Retry preservation (server retained old text/revision; local newer text/warning and disabled sends stayed intact). Combined detached-draft recovery alongside that unsaved entry is still explicitly unverified. | Final ≤4-minute combined-boundary check, with efficient labeled fixture setup and native actual actions; otherwise keep task BLOCKED at budget, not weaken criteria. No V2-07 implementation before its missing due-delivery reference. |

| 2026-11-08 04:08 IST | `V2-06` / `V2-07` | `V2-06` **VERIFIED**, including combined detached-draft + genuinely unsaved-entry recovery. All 53 final files matched `c34579b4…` and current app sources. `V2-07` **BLOCKED**: its missing due-delivery reference plus independent clock episode cannot fit before the agreed ceiling. No acceptance weakened. | Budget pause. Owned 5310/8890 services stopped; exact world removal and free ports verified. Reviewer fixtures/sessions cleaned. Resume V2-07 reference-first with a new owned world and agreed ceiling. |

| 2026-11-08 04:12 IST | `V2-07` | New 120-minute ceiling approved. Reused saved receipt/reference inventory; only due delivery is missing. Ego metadata reports existing source space 42 as `agentDelegatedToUser`. No page content inspected, takeover attempted, new space/profile, source fixture, service or application change. | Request explicit reference-control handback before observing the missing case; do not bypass the ownership gate. |

| 2026-11-08 04:20 IST | `V2-07` | User explicitly authorized handback; reclaimed only existing source space 42 and confirmed the authorized channel. Scheduled one own bold fixture for 04:30 Asia/Calcutta; Scheduled (1), preserved unrelated Drafts (1), channel composer blank. Saved exact predeclared cases/queue identity/capture; no reauthentication, source clock or new browser space. | Observe no-early-post and due delivery, then cleanup/handback. Inspect existing clone clock core and prepare a fresh frozen owned runtime; no implementation change assumed. |

| 2026-11-08 04:26 IST | `V2-07` | Source at 04:25:47: one exact queued UUID/time/body, zero matching channel posts, composer blank and Drafts (1) preserved. New frozen runtime copied from the dirty tree; all 53 hashes match `c34579b4…`; template precheck passed without lifecycle changes. Owned PIDs 46120/46121 listen on 8890/5310 and record a fresh world, never the retired connection. | Wait on the actual source queue transition at due, then finish exact-post/reload reference and independent clone checks. No app changes or clone clock advance; ~105 minutes remain. |

| 2026-11-08 04:34 IST | `V2-07` | Missing source reference **OBSERVED**: queued/no early post; actual queue auto-removal at 04:30:01, one Srijan/channel/bold post timestamped 04:30:00, same single post after reload, Scheduled empty/Drafts (1). Deleted only own exact posted fixture, preserved original join/group draft/blank composer, returned space 42 to user control. | Fresh independent UI reviewer owns native channel/self-DM/thread and working-copy/clock/reload cases; separate core reviewer owns bounded backend/atomicity/world-isolation evidence. Parent is sole integrator; no application edits yet. |

| 2026-11-08 04:37 IST | `V2-07` | Independent core review **PASS**: 4 focused existing backend cases; exact two-world private-UI boundary probe; no message changes before due, one correct rich post at due, zero/repeat processing idempotent, untouched world unchanged/inaccessible, owned test worlds verified removed. No relevant static finding and no app edit. A probe-only bold-projection expectation error is retained with corrected passing evidence. | Native multi-target/reload/working-copy reviewer still running; task remains IN PROGRESS, not accepted on backend evidence alone. |

| 2026-11-08 04:44 IST | `V2-07` | **VERIFIED**: independent native3target checks, exact unchanged/changed working-copy behavior, repeated processing and reload passed; targeted stale due Send Now left complete SQL snapshots unchanged and recovered via Refresh. Parent checked raw transitions/capture hashes, live prior messages/drafts and all53 frozen/current-source hashes. Source fixture/control and reviewer browsers cleaned; exact owned PIDs/world retired via SIGTERM, ports free. | Continue V2-08 reference/contract child inventory. No app changes for V2-07. Preserve in-place realtime-removal gap under V3-01/V2-16, plus existing source API/DST/human/group/full-V2 gaps. |

| 2026-11-08 04:49 IST | `V2-08-M` | Child inventory fixed observed UI vs explicit clone contracts vs blocked source cases. Natively reproduced Sunday's duplicate Tomorrow/Monday in fresh owned runtime/world; retained original FAILED receipt. Small shared-menu guard now suppresses Tomorrow when its date equals Monday; no caller/API/state/dependency changes. Frozen `8a9f1ed0…` (53files, backend unchanged); independent Sunday/Saturday keyboard/narrow/queue recheck running. | Finish this child before the next. New owned runtime is `queue-20261108c-runtime`, PIDs69734/69735 on8890/5310; primary repro browser49 finished. Preserve general control draft; no source access/reclaim. |

| 2026-11-08 04:56 IST | `V2-08-M` / `V2-08-P` | Menu child **VERIFIED**: independent Sunday2/Saturday3 keyboard/focus/custom-cancel/narrow/quick-choice checks passed; parent checked live14 unchanged messages, control draft, two scrubbed own tombstones, capture and all53 hashes. Reviewer50 finished. World now SaturdayNov14 04:18 Asia/Calcutta, ready for the saved late-evening past-selection case. | Continue only V2-08-P next on the same frozen code; no rebuild assumed. Preserve original failure, screenshot's transient-resize limitation and all unobserved source gaps. |

| 2026-11-08 05:10 IST | `V2-08-P` / source authorization | Past-selection child **VERIFIED** on existing code; rich draft/control/messages intact, no submission, reviewer51 finished. User newly authorized “do as many checks as u need” for missing source Date/invalid-time references; no account/channel settings or reauthentication permitted. | ~61 minutes remain to06:11. Continue explicit clone time contracts, then missing authorized Date/time references; source42 has not yet been reclaimed. Existing runtime frozen `8a9f1ed0…`, owned clock now Nov14 22:45 Asia/Calcutta. |

| 2026-11-08 05:31 IST | `V2-08-T1–T4` / `V2-08-E` | Public time-family clone contract **VERIFIED**, including exact full-table rejection snapshots (not source API parity). Authorized source Date/time reference **OBSERVED**: accepted numeric/ISO/English date input, invalid/relative reversion, min+5m/max120d clamp/calendar caps, future arbitrary6:07 input and exact typed Tomorrow queue after reload. One own queue deleted, group draft/blank channel preserved and source42 handed back. | New coupled input/clamp childE implemented in shared modal, no backend/dependency changes; frozen `4e4193f5…` and new owned d-runtime PIDs16323/16324. Fresh UI/static acceptance next; ~40min remain to06:11. Old c-world/runtime retired with proof. |

| 2026-11-08 05:36 IST | `V2-08-E` | Independent static review found a blocking pending-Date focus path: Calendar navigation can leave raw typed Date visible while Schedule would use prior Date. Also flagged legacy English-year parsing and inability to leave Time empty while editing. Original findings retained; independent UI reviewer is targeting reproduction before any repair. | E is NOT accepted. Keep frozen deployment unchanged until reviewer finishes; then one minimal root-cause repair plus targeted fresh rechecks. Source cleanup remains complete. About35min remain to06:11. |

| 2026-11-08 05:53 IST | `V2-08-E` R1 / new M2 reference | Native original failure confirmed, then one minimal repair; independent exactwrong-time regression now queuesNov10 06:00 correctly with rich/reload/cancel preserved, parser/empty-Time/anchor and static checks pass. Narrow Cancel/reopen/settled overflow remain **UNVERIFIED**, targeted check running. | Frozen e-runtime `4ad282c3…`, PIDs36028/36029 on8890/5310; d-world retired with proof. Source focused followup proved actual native past/malformed/too-nearTime queries preserve6:07; no submits, own unsent fixture removed, source42 handed back/groupDraft1 preserved. Newly observed recent custom quick slot recorded as pendingM2, not silently accepted by M. ~18min to06:11. |

| 2026-11-08 06:01 IST | `V2-08-E` narrow gate | Native Cancel, correctly focused popup Escape, preserved rich/control drafts and settled reopenings now pass. **No-overflow gate FAILS:** stable390px viewport gives375px client/395px scroll width. A rapid reopen during width transition also missed; correlated timing is not a proven cause. | E remains **PARTIAL**, not accepted. Last bounded read-only/explicit diagnostic is locating app/pseudo/extension overflow; no global clipping or extension/profile reset to manufacture PASS. Keep original failures and all targeted results. ~10min remain; do not start V2-09+ or weaken the gate. |

| 2026-11-08 06:06 IST | `V2-08-E` closeout — PARTIAL | Final diagnostic: hiding only injected Grammarly hosts removes local editor overflow, NOT375/395 document overflow; exact styles restored. Root remains unresolved, no CSS guess/extension-only blame/PASS. Parent verified53frozen/51current-source hashes, full14Message baseline hash unchanged,0pending/activecompose, own queue scrubbed and own drafts empty. | Exact owned PIDs36028/36029 SIGTERM after cwd/command checks; exact world absent,5310/8890 free, sole ready template unchanged. All reviewer spaces finished; source42 handed back with own fixtures removed/groupDraft1 preserved. Last-observed recent custom6:07 preference was not reset. Stop before06:11 at genuine acceptance blocker. No V2-09+, commits, reauth or frontend checks. |

| 2026-11-08 08:03 IST | Continuation authorized / `V2-08-E` transfer gate | User approved120minutes and scoped source42 takeover when needed; no reauth/settings changes. Execution ceiling10:03IST. Current51 source files still match retired R1 snapshot `4ad282c3…`;5310/8890 free. Cosmetic/usable overflow alone is nonblocking under the explicit agent-transfer criterion. | Stand up fresh owned world/runtime; independently check narrow reachability and native click reliability using saved reference. Do not reuse retired connections or repeat pixel/overflow diagnosis as an acceptance requirement. No implementation change assumed. |

| 2026-11-08 08:12 IST | `V2-08-E` transfer review | Three narrow Cancel/reopen cycles plus888↔390 transitions passed; prior rapid miss did not recur. Narrow native original-Date-blur path queued exactrichNov10 06:07 /00:37UTC once and survivedreload/control checks. No app changes. | RescheduleCancel not verified in this run: nativeclicks met timestampspan while actions require rowhover/focus. Targeted reveal-aware recheck only; preserve raw blocked-click evidence, do not repeat passed cases or assume cause. f-runtime unchanged/live. |

| 2026-11-08 08:16 IST | `V2-08-E` | **VERIFIED_BOUNDED_TRANSFER** under user-approved UI tolerance. New native narrow cycles/viewport transitions/correctrichqueue/reload/control cases passed; targeted RescheduleCancel passed at390/888 after standard rowhover reveal. Earlier misses/timeouts retained without unsupported causal claims. Parent checked53frozen/51current files and complete14Message baseline/zero pending-compose/empty own drafts. | f-world/services remain owned and unchanged. Continue M2 missing source recent-choice semantics before implementation; use only newly authorized source42/testchannel, exact own fixtures, no settings/reauth. Budget10:03IST. |

| 2026-11-08 08:58 IST | `V2-08-M2` reference/implementation | Authorized native reference now proves custom/reschedule replacement, chronological recent choices, default quick nonreplacement, deletion/reload retention and exactToday08:45 quick enqueue. Recent offered with220s remaining, omitted62s after time; no next-day rollover or exact-second boundary claim. All4 own queues/canaries cleaned; source42 handed back08:46 with groupDraft1/originaljoin/blankchannel. Backend-only immutable g-stage passed58 focused assertions with own-world cleanup, no backend defects. | Minimum three-file persistence/DTO/shared-menu implementation frozen in NEW h-runtime `2010b6ca…`; all backend files identical to reviewed g. Final independent native/UI+static acceptance running; M2 NOT accepted yet. f retired with14Message/zero-pending/zero-compose/ownership/drop proof. Only h-world/services now live; budget10:03IST. |

| 2026-11-08 09:05 IST | `V2-08-M2` native review — PARTIAL | Native custom/reschedule/delete/default/recent-keyboard/reload and fresh-clock near/expiry flows behaved as expected; all53files unchanged, queues/compose cleaned, space62 finished. Reviewer did not inspect exact body/blocks while rows were pending, so no acceptance promotion. Parent independently recomputed ORIGINAL SQL row-to-JSON full14Message hash and confirmed7997349f…/zero pending-compose/empty drafts/all53+51files. | H remains frozen, no app defect or repair inferred. Targeted followup only: native custom+recent rich queues with exact pending author/body/blocks/time snapshots;888/390Cancel reachability/preservation and optionalSaturday fallback. Preserve initial partial/raw limitations. Budget10:03IST. |

| 2026-11-08 09:59 IST | `V2-08-M2` bounded closeout | H workflow/rich/backend evidence completed. Independent event trace then proved pointerdown on button but mouseup on composer DIV after client390→375/trigger x340→325. Original overflow origin remains unknown. Small `html { scrollbar-gutter: stable; }` reserves space without clipping; fresh frozen I `17dcfc8a…` passed independent 3 settled native cycles, 888 CustomCancel preservation and custom/recent exact pending UTC queues/reload/deletion, with static PASS. | **VERIFIED_BOUNDED_TRANSFER**, not full accessibility/source API/hardware or actual trained-agent-transfer acceptance. Parent checked 53 frozen/51 current hashes, original 14Message hash, zero pending/compose and empty drafts; retired exact H and I PIDs/worlds, ports5310/8890 free and sole template unchanged. No next child started near ceiling; resume Z/DG/DF/A with new owned world. |

| 2026-11-08 10:36 IST | New budget / `V2-08-Z` | User approved120 minutes after the previous budget expired. New stop12:31IST. Fixed one account-zone checklist before any app edits; reused accepted results and saved source zone caption. Fresh J has exactly the accepted I code (53files, no delta). Independent code/backend and Ego reviews started in parallel with the full checklist, expected/observed verdicts and exact pre-cleanup saved-data requirements. | Parent alone edits shared code. No implementation change assumed. On a repeated action failure: capture events, test one cause, then record a blocker if unresolved. Approximate time so far: reference reuse1m, implementation0m, setup/verification4m, repeated work0m. |

| 2026-11-08 10:44 IST | `V2-08-Z` complete | Parallel code/backend and native reviews used one checklist. Native account-zone conversion, exact rich saved row/reload and browser/account-zone changes passed. Parent closed the reviewer's checksum-method gap with the original canonical SQL method, not a new review loop.47 backend checks passed; own probe world dropped, browser73 finished. | No app change. J remains owned/live, pending0/compose0, General empty and Engineering control exact. Next DG. Approximate time: reference1m, implementation0m, verification/setup11m wall (parallel overlap), repeated work0.5m. Source zone-caption reused; no source settings change. |

| 2026-11-08 10:50 IST | `V2-08-DG` repair candidate | The fixed tracker requires invalid_time for a nonexistent NY local time. Focused original reproduction returned invalid_arguments. Changed only that gap branch to raise invalid_time; malformed input still returns invalid_arguments. Strengthened one backend test and clarified the clone SPEC; focused test passed. J retired with exact ownership/world/template proof. Fresh K changes only scheduled_ui.py from J. | Code/backend and native reviews now run in parallel on the one fixed DG checklist: rejected gap with full state equality, then one valid03:30→07:30UTC rich queue regression. No repeated Z/M2 review. Time so far≈reference0m, implementation1m, setup/verification5m, repeated work0m. |

| 2026-11-08 11:04 IST | `V2-08-DG` recovery blocker / repair |39 backend checks passed, but native rejection recovery failed: generic uncertainty notice and disabled Schedule after correcting time. Saved state stayed intact. Parent separated typed invalid_time from unknown outcomes in the shared API/hooks/modal/reschedule paths. Unknown results still require reconciliation. K retired with exact owner/drop proof; fresh L `6cfd8b1d…` changes five frontend files only. | DG remains unaccepted. Targeted parallel reviews repeat only failed gap→corrected-time recovery and one committed-response-loss safety regression. Passed backend/Z/M2 results reused. Original failures preserved. Approximate DG time so far: reference0m, implementation4m, setup/verification10m, repeated failed-case work2m (overlap excluded). |

| 2026-11-08 11:12 IST | `V2-08-DG` targeted phase guard | Native L gap recovery and the committed-response-loss safety check passed. Static review found a separate boundary issue: a refresh error after a successful reschedule could be treated as a mutation rejection. Added a local action-completed guard. No other code changed. L retired with exact baseline/owner/drop proof; fresh M differs only in that guard. | Reuse all passed L and backend checks. Review only the post-success refresh fault and reschedule validation path. No broad review restart. Approximate DG time so far: reference0m, diagnosis/implementation10m, setup/verification14m, targeted repeat3m (reviews overlap). |

| 2026-11-08 11:16 IST | `V2-08-DG` complete | Gap rejection/correction now passes with exact rich saved data. One committed-response-loss case stays blocked after input changes. The targeted reschedule case confirms that post-success refresh failure blocks stale controls; manual Refresh shows the committed row unchanged. Parent verified53/51+test/SPEC hashes, canonical14Messages/control and pending0/compose0/Generalempty. | Reused K39backend and passed L cases. M stays live for DF; no source visit or frontend suite. Approximate DG time: reference0m, diagnosis/implementation11m, setup/verification16m, targeted repeat5m (reviews overlap). All original failures remain in receipts. |

| 2026-11-08 11:23 IST | `V2-08-DF` complete | Native rich first-fold queue/reload and41 backend checks passed on unchanged M. Parent verified53/51+test/SPEC hashes, canonical14Messages/control, pending0/compose0/Generalempty. One future clock fixture only; no source visit or app change. | Next A1 is backend-only failed delivery after archive. Keep source fold policy blocked. Approximate time: reference0m, implementation0m, setup/verification6m, repeated setup0.5m for expired-object receipt correction (reviews overlap). |

| 2026-11-08 11:28 IST | Main cleanup / A1 start | M retired after exact53/hash/baseline/control/pending0 and owner command/cwd checks. Its database is absent,5310/8890 free, template unchanged. DF space77 finished once. | A1 runs only an own disposable backend world against frozen M code. No main URL remains valid. A separate read-only audit checks saved source gaps, with no live browser/source action. |

| 2026-11-08 11:39 IST | `V2-08-A1/A2` backend contracts complete | Archived target failed/is_archived; lost membership failed/not_in_channel. Both retained exact rich payloads and did not post. A2 also preserved Ben's future row and authenticated queue isolation. Zero-advance snapshots and controls/messages stayed exact. Parent verified own world absence, template and frozen/current/test/SPEC hashes. | No app changes or browser/main-runtime work. A3 is next. Each task used one fixed checklist and one own probe. Approximate each: reference0.25m, implementation0m, verification2m, repeated0m. Source failure UI remains unobserved. |

| 2026-11-08 11:46 IST | `V2-08-A3` backend contract complete | Deactivated cloned author produced failed/account_inactive with exact payload retained and no post. Zero advance and all five rejected-write snapshots stayed exact. Private401 and public account_inactive match the existing SPEC; parent corrected its over-specified checklist without changing auth or rerunning probes. Original FAIL retained with scope-correction receipt. Own world absent, hashes/template unchanged. | No app change. Approximate reference0.5m, implementation0m, verification2m, repeated expectation review1m. R now gets one bounded permitted source Date/Time/expiry follow-up; other reference gaps remain. |

| 2026-11-08 12:00 IST | `V2-08-R` bounded reference / blocker closeout | Tomorrow/focused00:00 source options and committed midnight observed, then Cancel. One own11:57queue deleted and absence proven before waiting; recent option offered1.888s before target, omitted2.168s after on device-clock reads. No exact-zero/server-clock claim. Own observer cleared, Scheduledempty, original blank composer/join/history/groupDraft1 retained; source42 handed back without closing. | Bounded R1–R4 PASS, parent R still PARTIAL/BLOCKED. No app change or broad replay. Source other-weekday/cross-target/DST/access/server-rejection gaps remain unavailable. Approximate saved audit3m, live reference/wait11m, implementation0m, verification included, nonmutation correction1m. Stop before ceiling; V2-09 not started. |

### Next task handoff

`V2-01`–`V2-07`, V2-08-M/P and clone T1–T4 are independently VERIFIED only under
recorded bounded cases; do not rebuild or reopen them wholesale. Date/time-entry
childE is now **VERIFIED_BOUNDED_TRANSFER**: source-supported Date/time, correctrichqueue/reload, narrow cancel/reopen, viewport transition and revealed reschedule-Cancel checks passed on identical f-runtime. Userallows cosmetic/usableoverflow; historical anomalous clicks remain in receipts, without a causal-fix or actual trained-model-transfer claim.
Under the user's transfer-focused tolerance, overflow alone is nonblocking. M2 is now **VERIFIED_BOUNDED_TRANSFER** using source reference, backend/static checks and native H/I evidence. The final gutter mitigation prevents the observed pointer-layout shift in tested cases; it does not establish the original overflow origin. Modal Cancel still leaves BODY active: no focus-restoration or full-accessibility pass. Continue Z/DG/DF/A children next; zero overflow and pixel matching are not required.

The previous batch stopped before06:11 and retired e-runtime/all earlier connections; parent cleanup proof is `v2-08-entry-integration.json.parent_final_r1`.
**08:03–10:03 IST continuation closed before ceiling:** M2 final snapshot I is `17dcfc8abfa09bcd052b5c0dd18705da81e7d2d14639c44fd1c272a16796a35c` (53 files). Only style.css differs from H; backend and scheduling logic are unchanged. H and I are now **retired** after exact PID cwd/command checks and automatic owned-world deletion. Ports5310/8890 are free; no owned runtime/world remains. Never connect to any retired `world-url`. Backend-only G stays immutable with no services/main world. Parent acceptance/cleanup is `v2-08-recent-integration.json.parent_final_i`; native mitigation evidence is `v2-08-recent-gutter-ui.json`. Start the next child on a fresh owned world, preserving unrelated services5186/8766 and the dirty tree. Z/DG/DF/A were not advanced; V2 remains partial.
**10:31:34–12:31:34 IST budget closed at12:00 before ceiling:** Z, DG, DF and A1–A3 are complete under bounded clone contracts. R's additional native reference passed, but required source gaps remain PARTIAL/BLOCKED. V2-09 was not started. Do not invent source behavior or pad remaining time with repeated passed checks.

**Resources clean:** No owned main runtime or probe world remains. M PIDs15915/15916 and its exact database were retired with baseline/owner/hash proof (`queue-20261108-df/retirement.json`). Read-only audit verified all10 registered worlds from this budget absent,5310/8890 free, sole template unchanged and unrelated5186/8766 still listening (`queue-20261108-r/clone-resource-audit.json`). All M/L/K/J/I/H and earlier world connections are forbidden. Frozen M `35d7fc2d…` remains immutable evidence. Source42 was handed back before parent acceptance, without closing the user's tab; own queue was deleted before waiting, own observer removed, original composer/join/history/groupDraft1 preserved. No source setting/clock/API/token change or app change during R.

**Next:** Resolve only specifically named missing source evidence under a safe time/permission scope: other weekdays/rollover, cross-target recent scope, source DST/access/failed-delivery and genuine server rejection behavior. Exact-zero/server expiry is not proven by device-clock samples. No exhaustive grammar requirement is invented. Preserve accepted cases and original failures, all dirty work and unrelated services. Task checklists/ownership/baselines/acceptance are in `queue-20261108-{z,dg,df,a1,a2,a3,r}/`; latest reference/cleanup assessment is `queue-20261108-r/integration.json`.

Source42 remains user-controlled, with prior own fixtures cleaned and original
join/groupDraft1/blank channel preserved. User newly authorized scoped takeover
when missing reference blocks progress; no reauth/account/channel-settings changes.
Latest own customToday08:45 disappeared naturally from the source menu after08:45; no account/storage reset or hidden-preference restoration claim. The focused backend M2 probe used disposable own worlds only; all dropped and sole template unchanged. Startup proxy-environment and SQL setup mistakes are retained in runtime/integration evidence, not application defects. No source reauthentication, commit, frontend suite, lint,
typecheck, build or unrelated service reset occurred. Dembrandt remains uninstalled.

### Current baseline (2026-11-07)

- Starting revision: `582cc86`; clean working tree before this continuation.
- Existing V2 text-only implementation is preserved, not rebuilt. Fresh command
  `uv run pytest packages/chatter/tests/test_message_lifecycle.py packages/chatter/tests/test_ui_deleted_threads.py -q`
  passed **4 tests**, with 10 existing SQLModel deprecation warnings. This is a
  focused regression receipt, not independent V2 acceptance.
- PostgreSQL `chatter-pg` is available. Existing frontend/backend services already
  occupy the configured ports `5186` / `8766`; they are not owned by this
  continuation. Do not stop or reset them. New checks must own isolated worlds
  and separate ports.
- Ego reference access to the authorized Test workspace works. Restricted
  continuation evidence stays beneath `.local/chatter-ui/verticals/`; never
  publish login links, credentials or unrelated workspace content.

### Draft continuation (still partial)

New message drafts now persist independently of ordinary channel/DM/thread drafts,
including recipient-only selections, group-name proposals and revisioned deletion.
Historical integrated checks passed **604 Python tests** and **127 browser tests**
before the latest focus, card/selection, modal and textarea changes. Those retained
logs are not verification of the current UI or whole-V2 acceptance. The user has
stopped further frontend test writing/execution; current frontend verification is
visual and interactive only, with existing test files retained.

Srijan's Palace and Test remain the authorized reference workspaces; no further
sign-in or Mail work is authorized. Ego now reports an ended reference task as
user-owned with browser commands paused. After explicit user continuation,
reference access was recovered and supplemental scheduling cases were observed;
the reference task was then returned to user control.
Source group-name case coverage and complete
interaction/visual fidelity remain open; see the [current V2 receipt](verticals/02-message-lifecycle.md#current-continuation--separate-new-message-drafts-partial).
Rich composition now has a saved source reference, shared UI and Postgres-backed
blocks. The native editing engine was replaced with pinned Tiptap/ProseMirror.
Independent interactive reviews passed the previous transformation, inline-token
and link failures, exercised persistence/isolation, and targeted Undo/Redo, quote
paste, code styling and self-mention repairs. These are bounded passes, not full
rich-composition or pixel acceptance; source-equivalent narrow wrapping and other
recorded coverage gaps remain. A backend-only URL regression check passed 10
cases; a fresh owned world also preserved one UI-authored rich link after reload.
Source scheduling now covers channel/self-DM/thread queues, cancel-to-draft,
Send Now confirmation, and a functional settled calendar/time picker. Owned
fixtures were cleaned up. The bounded public scheduling core and private draft
adapters passed 21 focused backend tests. A live clone SDK probe passed nine
checks plus a separate UI-origin exclusion check; this is not live Slack API
parity. Historical browser review found a calendar crash and a saved-edit cancellation
failure. The current sequential continuation independently VERIFIED bounded
`V2-01` and `V2-02` on an owned frozen runtime, retaining prior failures and targeted
repair evidence. Bounded `V2-01`–`V2-07` are now VERIFIED; `V2-08` needs explicit scheduling-edge reference/contract children
and a new execution budget. Remaining scheduling cases and whole-V2 acceptance
remain open.

**One of eight verticals is accepted; V2 remains partial.** No later vertical has
advanced, and no commit was made.

## Evidence layout

- [`f5/report.md`](f5/report.md): completed integrated acceptance, final 41 browser tests, backend verification reuse, artifact checks and handoff boundaries.

- [`f4/report.md`](f4/report.md): source-exercised parent/reply reactions, bounded removal, integrated workflow acceptance, 40 browser tests and 565 backend tests.
- [`f3/report.md`](f3/report.md): durable source-exercised thread conversations, same-world SQL/SDK checks, desktop/narrow captures and 31 passing browser tests.
- [`f2/report.md`](f2/report.md): source-exercised older-history scrolling, underfill/error repairs, same-world DOM/SQL/SDK checks and 21 passing browser tests.
- [`f1/report.md`](f1/report.md): accepted hover/keyboard message actions, narrow-layout repair, reviewed local screenshots and 14 passing browser tests. The historical baseline below remains unchanged.
- [`verticals/01-acceptance.md`](verticals/01-acceptance.md): historical bounded conversations/people acceptance, requirements and remaining gaps.
- [`verticals/02-message-lifecycle.md`](verticals/02-message-lifecycle.md): message lifecycle implementation evidence and remaining gaps.
- [`comparison/report.md`](comparison/report.md): implementation results, measured visual matches/gaps, 12 browser tests, 550 backend tests and exact final verification commands.
- [`comparison/states/`](comparison/states/): reviewed local screenshots and measurements for all five workflow states, plus a narrow supplemental check.
- [`../../apps/chatter-web/README.md`](../../apps/chatter-web/README.md): frontend install/start/stop/reset instructions and bootstrap contract.
- `reference/`: reserved for source material cleared for redistribution; no source pack is published here yet.
- `../../.local/chatter-ui/`: ignored scratch space for source captures, source/local difference images, raw test logs and sensitive diagnostics. Never stage its contents.

The five original workflow reference states and the then-current implementation were captured and compared locally. Source PNGs, sanitized DOM, styles, state notes and manifest passed the capture-pack checks, but Slack asset redistribution rights are unresolved. The source pack and its derivative difference PNGs therefore remain ignored, with exact relative paths in the comparison report. Public local screenshots are not a substitute for a shareable source pack or a claim of pixel identity. Add source artifacts only after privacy and reuse review; Git tracking does not imply permission to redistribute third-party material.

## First workflow

1. View a channel's sidebar, timeline and empty composer.
2. Switch to another channel and back.
3. Enter an approved synthetic message.
4. Send it once.
5. Reload the same channel and confirm the message persists.

Use five reference states: `general`, `engineering`, `draft`, `sent` and `reloaded`. Record viewport, browser, theme, data mapping, selected channel and scroll/focus state. The capture contract uses a 1280 × 720 CSS-pixel viewport at device scale factor 1 and 100% zoom.

## Reconstruction approach

Capture the relevant structure and measurements, implement real React components, connect them to the existing API and iterate on visual differences. Do not substitute an unrelated chat product, render source screenshots as the interface or assume a downloaded production bundle is compatible with Chatter.

Use `conversations.list`, `conversations.history` and `chat.postMessage` for the first workflow. Postgres remains authoritative. Browser-only state is not a substitute for persisted messages. Older history loads on upward scroll through the existing history cursor. Thread conversations now use the existing replies/posting methods. Parent/reply reaction controls use the existing addition and bounded removal methods; see the historical feature reports. Search, DMs, files and settings were outside that increment.

## Independent verification

Visual evidence matches viewport, theme and interaction state, while explicitly documenting the source-workspace versus Chatter-seed data differences. Functional evidence checks channel isolation, sending, error handling and persistence through reload, with independent database assertions. The report lists the large omitted-onboarding/asset gaps separately from exact header/composer geometry matches; an image score is not application completeness.

The comparison report should identify the code revision or dirty-tree state, commands run, results, source/clone artifact paths and known limitations. Keep private paths, credentials and personal data out of shareable reports.

## Privacy and reuse

Use only the approved synthetic workspace and honor the user's authorization scope.
The user has authorized dummy-workspace fixture testing, including synthetic
messages, conversations, membership changes and dedicated test apps; the current
closeout also authorizes attempting a third disposable human account. Reuse that
authorization rather than requesting approval for every fixture post. Purchases,
real-person invitations, unrelated workspaces and account/security ownership
changes remain outside it. Never capture credentials, browser storage,
authorization headers or unrelated private content.

Raw and unreviewed captures belong under `.local/chatter-ui/`, outside the public evidence directories. Promote only reviewed, shareable files into `reference/` and `comparison/`. If redistribution rights for an image, font, CSS or other material are unresolved, keep it out of those directories and document a substitute or limitation. Do not embed proprietary executable bundles.

## Primary references

- [Microsoft Research: FaraGen1.5](https://www.microsoft.com/en-us/research/articles/fara1-5-computer-use-agent/): observed interaction trajectories, coding-agent construction and iterative human testing.
- [Plato: Web Clone Bench](https://plato.so/research/web-clone-bench/): application exploration, domain expertise, QA and state-aware workflow tests.
- [REAL, sections 3.2–3.4](https://arxiv.org/html/2504.11543v1#S3): React/Next.js implementations with deterministic data and browser-local state. Chatter deliberately retains its shared Postgres backend instead.

These describe other systems. They do not establish measured fidelity for Chatter or disclose every vendor's internal reconstruction process.

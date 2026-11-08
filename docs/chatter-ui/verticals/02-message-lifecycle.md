# Vertical 2 — message lifecycle

**Status: unfinished.** Rich content now reaches the shared composers, message rendering, Postgres drafts and public message projections, but independent interactive review found blocking editing defects. Neither this implementation nor the historical text-only checks establishes full vertical acceptance. Required source fidelity and public API behavior must be verified under the [vertical completion policy](../README.md#vertical-completion-policy). The V1 closeout regression run is not V2 acceptance.

The historical lifecycle baseline provided plain-text edit and delete controls for the signed-in author's live messages in writable channel and thread views. Edit is inline, prefilled, cancellable with Escape, and marks edited messages. Delete asks for confirmation and explains retained replies. Rejected writes remain editable; an uncertain outcome locks that message until a read-only reload, without retrying the write. Confirmed changes are overlaid by channel and timestamp at the App boundary so channel history, confirmed composer posts and thread reads cannot resurrect deleted text. Thread reads refresh after mutation without resetting drafts or channel pagination.

Deleted roots with replies retain the sanitized placeholder and thread, including new replies; roots without replies disappear. Deleting a reply updates the displayed count. These display semantics are Chatter-specific and do not imply a Slack public API contract. The bounded text/rich `chat.update` and `chat.delete` contract is documented in `packages/chatter/SPEC.md`.

Source observation in taskSpace 19: the synthetic deleted parent remained visible as “This message was deleted.” with its replies, and a subsequent synthetic reply appeared in the thread. The source menu and inline prefilled editor were revisited; Escape canceled editing. Source menu/edit captures (`/tmp/chatter-source-lifecycle-menu.png`, `/tmp/chatter-source-lifecycle-edit.png`) and local thread menu/edit captures (`/tmp/chatter-local-thread-menu.png`, `/tmp/chatter-local-thread-edit-final.png`) were visually inspected with local fonts loaded. The local menu intentionally contains only the supported actions, and the plain-text editor lacks the source's rich formatting toolbar; the narrow split-thread layout also differs from source. Screenshots are temporary evidence, not acceptance.

## Queue continuation — 2026-11-08

Execution ceiling: 120 minutes, approved by the user. Existing implementation and historical failures are preserved. No frontend test suite, lint, typecheck or build is authorized; frontend checks are interactive only.

### `V2-01` — VERIFIED: calendar crash verification

Acceptance fixed before implementation/review, using saved `scheduling-reference-20261107/time-control-observed.json`, `time-control-calendar.png`, and historical `scheduling-verification-20261107/interactions-repair.json`:

1. With a settled synthetic channel draft, open Schedule message → Custom time → date; the calendar renders with real day buttons, without blanking the app or losing the draft. Exercise the saved empty-comparison-date crash path as well as reopening a settled selected date.
2. Navigate next/previous month and year where enabled; select a future day, reopen and select Today. Selected date and field agree. Calendar is opaque and hit-testable, matching the saved settled reference rather than superseded dimmed captures.
3. Escape closes the calendar first and returns focus to the date field; Cancel/Close exits scheduling without posting or queuing. The same draft survives navigation/reload after saving settles. Reopen/cancel at desktop and narrow width without inaccessible controls or document overflow.
4. Inspect applicable UI date labels, focus and source geometry at 1440×900/DPR1/fonts loaded. Record differences honestly; do not turn timezone/seed-date differences into defects or claim whole-modal pixel acceptance.
5. Confirm no unintended message/queue writes from opening/selecting/canceling. This task does not mutate backend calendar state, so scheduling authorization, API rejection, due delivery and DST remain owned by their later tasks, not claimed here.

The existing `displayDate` guard was already present; no application repair was needed. Fresh independent native browser review passed all five bounded cases on owned ports 5310/8890, snapshot `bba2b4616dcc9e8870093974e2be92a66e439c0c7d175c1f900df19083d46056`. The calendar measured 349×372px at 1440×900/DPR1/fonts loaded; Escape returned date-field focus and the draft survived navigation/reload. At 390×844, document client/scroll widths both measured 390px. Smaller chevrons and slight grid-spacing differences remain; this is not whole-modal pixel acceptance. Passive network evidence showed only draft-save POSTs, unchanged visible messages and no scheduling submission; no independent database-wide queue snapshot was taken. Own fixture was cleared and reviewer session closed. Raw receipt and verified captures: `.local/chatter-ui/verticals/02-message-lifecycle/queue-20261108/v2-01-calendar.json`, `v2-01-desktop.png`, `v2-01-narrow.png`; `runtime.json` identifies every frozen application file.

### `V2-02` — VERIFIED: edited queue recovery and targeted repairs

Acceptance fixed before review, reusing saved `scheduling-reference-20261107/reference.json`, `edit-scheduled.png`, `supplemental-recovery-reference.json` cancel-to-draft observation and exact historical `scheduling-verification-20261107/interactions-repair.json` failure:

1. Schedule one owned rich channel draft for Tomorrow; identify its UUID. Reschedule to a distinct future time, reopen Edit, append distinct content, Save changes, then Cancel schedule and save to drafts. Queue row disappears, exactly one editable recovered draft retains the UUID, latest rich body and exact destination. No message is posted.
2. Navigate/reload and reopen the recovered draft. Requeue it once, reopen Edit again without UUID/revision errors or Draft unavailable; saved body and destination remain correct. No ghost draft remains alongside the queued item. Discard/cleanup affects only the owned fixture.
3. Check relevant canceled/rejected/stale/unknown actions preserve recoverable content without automatic resubmission or unintended posts. Use scoped browser fault interception only if available; unavailable cases remain explicit gaps rather than implied passes.
4. Independently check persistent revision/state, author/access/world boundaries through focused existing backend cases or read-only runtime state; private UI cancel/edit adapters are not invented public Slack methods. Calendar/V1 navigation regressions are limited to affected interactions; source scheduling API parity, DM/thread variants and due delivery remain separate queue tasks.

Inspection found the previously deployed fixes already present in `useComposeDrafts.cancelRow` and `scheduled_ui.cancel`: deleted linked tombstones omit stale draft revisions and recovery restores the latest saved queue body. The fresh UI reviewer passed the exact historical main chain with rich body/reload/same UUID/no ghost. Six existing focused backend checks passed; a targeted two-world HTTP/SQL probe additionally passed the exact linked-tombstone chain, latest rich blocks/owner/destination, stale/foreign/world rejection, and unchanged complete Message snapshots after every request. Receipts: `queue-20261108/v2-02-recovery.json` and `v2-02-state.json` beneath the existing private evidence directory.

A targeted committed-cancel/lost-response check then **FAILED**: the advised Refresh Scheduled cleared the queue but left Drafts (0) until full page reload. Reload recovered the correct single rich draft; no data loss or unintended post was observed. Root cause is read-only refresh updating only scheduled state while the compose-draft hook retains its linked tombstone. Repair acceptance adds: the offered refresh must expose the authoritative recovered draft immediately, preserve pending/newer local draft edits, and remain blocked on failed reads; it must not retry the write. The first repair added a guarded authoritative draft-list merge alongside the existing Scheduled refresh. The original reproduced failure passed its first targeted recheck: offered refresh exposed one editable latest-rich same-UUID draft without reload, including after a failed read and retry. Independent static review then identified two safety risks in that new merge; request-start state guards now preserve newer edits/action errors, and a failed combined read retains the warning/retry until both reads succeed. Targeted interactive rechecks passed both cases, including a held list response crossing a committed send with a lost response. A subsequently discovered enabled-looking Send control was retained as FAILED, then repaired with explicit disabled/button/form/Enter wiring while leaving recovery text editable; targeted native review observed disabled=true, accessibility disabled, editable text and zero attempted send requests on Enter. All original failures remain in the raw receipt, superseded only by named rechecks.

Final frontend snapshot: `1f8dd87b723db71734116469311ba37c00a93a4ff958765f27ef5709e2accda1`, owned ports 5310/8890, `queue-20261108/runtime-r3.json`; all 53 manifest files were rehashed unchanged after the final review. Backend modules did not change, so the earlier independent exact-chain/rejection/isolation/Message-snapshot passes remain applicable. Raw `v2-02-refresh-code.json` contains the independent safety findings and passing targeted rechecks; `v2-02-recovery.json` contains the UI passes and verified capture paths. Every reviewer cleaned only its own fixtures/session. No frontend tests, lint, typecheck or build ran, and no commit was made. This closes only the bounded V2-02 task, not complete scheduling, New-message behavior, matched whole-surface pixels or V2 acceptance.


### `V2-03` — VERIFIED: saved channel scheduling

Acceptance fixed before review, reusing the saved scheduling menu/list reference (`scheduling-reference-20261107/reference.json`, `schedule-menu.png`, `scheduled-list.png`) and saved draft navigation observations; no missing live source visit is needed for these bounded surfaces:

1. Save an ordinary rich channel draft, navigate away/reload, reopen that exact saved target from Drafts, then use Tomorrow at 9:00 AM. One queue item has exact body/blocks/channel/author and the actor-timezone future instant; the ordinary submitted draft clears and nothing posts. Reload preserves one authoritative queue item, without a ghost draft.
2. Cancel before scheduling writes no queue/message. For a rejected schedule, the recoverable draft/body remains, no queue/post is created, and explicit recovery is available; distinguish injected UI rejection from actual backend validation evidence.
3. Lose the response after one actual UI scheduling request commits. UI must expose uncertainty and prevent automatic resubmit; read-only recovery/reload discovers exactly one queue item at the original destination/time/content, with no duplicated message/queue. Protect newer content and unrelated target drafts using existing generation/revision mechanisms.
4. Reuse the independently checked unchanged backend atomic-draft adapter/isolation evidence from V2-02 only where it applies; run the smallest existing missing backend case if required. Public SDK parity, DM/thread, schedule edits/actions and due delivery remain their own tasks. V2-01 calendar review remains current; only affected composer/navigation/keyboard checks are repeated.

Inspection: `App.scheduleMessage` routes ordinary drafts through existing `drafts.schedule`; channel and thread share the revisioned atomic `/ui/draft-schedule` adapter. No implementation change is assumed necessary. Independent initial review used frozen `runtime-r3.json` (`1f8dd87b…`) on owned ports 5310/8890. It passed rich saved-draft reopening, correct single queue after committed-response loss/reload, no ghost/post, Escape, injected rejection recovery and zero resubmit attempts; the smallest existing backend case passed actual stale/past-time rejection. It FAILED enabled-looking ordinary Send and its misleading additional warning after an unknown schedule. First repair: the ordinary composer now supplies the existing shared `sendDisabled` guard from its authoritative draft error (one line in App). Targeted review uses `runtime-r4.json` (`13a9fdb0ce6582f182bd51324f883fb9b5508f1a78fcee6c2af864e462f0364e`); it must also close initially unexercised normal confirmed-response and cross-target late-response cases. Original findings remain in `queue-20261108/v2-03-channel.json`. The first targeted repair recheck passed: Send/Schedule were natively/accessibly disabled under uncertainty, Enter attempted zero requests and added no misleading warning. Confirmed saved-rich scheduling cleared only the submitted ordinary draft and preserved the unrelated draft; one correctly authored/formatted/timed queue item survived reload. A held successful response disabled same-target editing; navigating to another target and editing there preserved that newer draft after release, without a wrong-target write or extra queue/post. Three intentionally submitted owned queues and both owned drafts were cleaned up; no message was posted. The parent rehashed all 53 frozen files unchanged. This closes bounded V2-03, not broader source API parity or whole-V2 acceptance.

### `V2-04` — VERIFIED: bounded self-DM and thread children

Saved reference: `scheduling-reference-20261107/supplemental-recovery-reference.json` selfDm/thread cases and original menu/time/edit observations. Distinct children avoid treating a thread parent as an ordinary DM target. No source API parity or unobserved multi-human-DM case is inferred from the observed self-DM.

- `V2-04-DM`: use an owned seeded self-DM (API conversation setup may be labeled fixture setup, not UI proof); save/reload its ordinary rich draft, schedule natively, retain one exact DM/author/time/body/blocks row after reload, clear only the submitted draft, preserve an unrelated ordinary channel draft and post nothing. Reopen queued Edit/cancel safely and verify destination identity. Existing shared rejection/unknown behavior is reusable only where the same current hook/rendering path applies; independently exercise any distinct path.
- `V2-04-T`: save a rich reply to an exact synthetic seeded parent alongside an independent ordinary draft in that channel; navigate/reload/reopen and schedule natively. Queue retains exact parent/channel/body/time, uses the observed Thread in… / Just you labeling and does not become a root post. Cancel-to-draft/requeue retains parent and UUID across reload. Changing the recovered draft to another destination must clear trusted thread metadata (an internal access/target invariant, not an unobserved Slack UI parity claim); verify through UI and the smallest existing backend reroute case if needed. Exercise distinct thread keyboard/cancel/uncertain controls so errors do not permit unintended sends. Preserve unrelated drafts and existing parent/replies.

Both children require independent review on the same frozen `runtime-r4.json` snapshot (`13a9fdb0…`), isolated reviewer sessions/fixtures, no frontend suites/checks, and honest reference/visual gaps. Backend unchanged; no rebuild was necessary. Fresh self-DM review VERIFIED saved-rich navigation/reload, one exact author/DM/time/blocks queue, selective clear, unrelated engineering draft preservation, same-UUID rich edit/cancel/recovered draft after reload, and unchanged empty visible DM history. Fixture conversation creation via API was explicitly setup, not UI proof. Shared current ordinary-hook/renderer rejection/unknown evidence was reused narrowly; separate DM fault injection, all-human/group-DM and full pixel/database-wide no-post proof remain unclaimed. Raw receipt: `queue-20261108/v2-04-dm.json`.

Fresh thread review passed saved-rich reply/reload, exact parent/channel queue, ordinary-draft independence, same-UUID cancel/requeue and destination reroute clearing trusted parent metadata, but FAILED Send reply still appearing enabled after a committed schedule response was lost. Guarded keyboard check hit a browser timeout and was not claimed. First thread repair wires the existing optional send-disabled state through App and ThreadView button/form/Enter paths while keeping recovery text editable. New frozen `runtime-r5.json`: `e2bd52af2afa4f443180788caa7cbd60b3a8693c3dc3a9fc88fcfc7123023f37`; the first targeted control repair recheck passed. Send reply and Schedule were natively/accessibly disabled after one committed scheduling response was lost, the editor remained editable, and native Enter attempted zero requests under a pre-network sentinel. The existing backend `test_cancelled_thread_draft_reroute_clears_thread` passed against asserted frozen modules in its disposable world. Independent static review also passed thread guard/writable/pending semantics. Parent rehashed all 53 frozen files unchanged. Reviewers cleaned their own drafts/queues/sessions, preserving seeded parents/replies and each other's fixtures. Original failures are retained in `queue-20261108/v2-04-thread.json`, superseded only by `targeted_r5_recheck`; DM evidence remains valid because its rendering and backend modules were not changed. Both bounded children close VERIFIED; no unobserved human/group-DM, exhaustive keyboard/race, broad pixel or whole-V2 claim is made.

### `V2-05` — VERIFIED: queue editing/rescheduling

Acceptance fixed before review using saved source `reference.json` edit/reschedule observations and `edit-scheduled.png`. Reuse current V2-02 and V2-04 rich content-only/time-only persistence passes plus V2-02 focused backend stale-update rejection; inspect only missing or affected cases, not a new broad survey.

1. Open one owned queued message; change only content and save without changing due time/target; change only time without changing body; same UUID and latest values survive reload. Existing exact current receipts may satisfy these already-exercised cases.
2. Open reschedule, select a different time, then Cancel/Escape: authoritative queue/revision remains unchanged. Leave a content edit without Save changes: the working buffer may persist, but authoritative queued content/time must not change; no post or unintended schedule update.
3. With two independent clone sessions, let a stale content editor remain open while another session reschedules/updates the same owned item. The stale Save must fail visibly, retain recoverable local content and leave the newer queue/revision intact. Read-only refresh/reload must not silently apply that old buffer or automatically retry the write. Distinguish existing persisted edit buffers from an independent ghost draft.
4. Exact identity/target/no-post and relevant keyboard/focus checks apply; shared authorization/world/revision tests are reused only on unchanged backend modules. No unavailable source API or whole-modal parity is inferred. Clean only owned fixtures and sessions.

Fresh review ran on frozen `runtime-r5.json` (`e2bd52af…`) at 5310/8890; no implementation change was needed. Native Cancel/Escape preserved authoritative row/revision, and leaving an unsaved edit preserved the linked buffer without changing queued content/time. The initial guessed “Saved” wait timed out; it was retained as a verification blocker, not mislabeled an app failure. Targeted continuation used actual read-only buffer revisions: session A's working buffer persisted, B advanced the queue from 9:00/revision 0 to 10:00/revision 1, and A's old Save visibly failed, kept its local content and left B's full queue unchanged. Reload/navigation preserved that buffer and current queue, with exactly one update attempt and no automatic retry in passive session evidence. The stale local time banner stayed old until navigation (no live-sync claim). Both owned sessions and fixtures were cleaned. Receipt: `queue-20261108/v2-05-edit.json`; verified stale rejection capture `v2-05-stale-rejected.png`. No database-wide no-post, exhaustive race or whole-V2 acceptance is inferred.

### `V2-06` — VERIFIED: Delete / Send Now and recovery boundaries

Acceptance fixed before review, using saved `delete-scheduled.png`, `reference.json` delete dialog and `supplemental-recovery-reference.json` Send Now confirmation. Reuse current same-UUID cancellation and unchanged backend send/delete/repeated-call rejection evidence where applicable.

1. Open each distinct native confirmation on an owned queued rich message. Delete names its destination and offers Save as Draft / Cancel / Delete; Send Now offers Send Later / Cancel / Send Now. Cancel/Escape does not change queue/revision/drafts/history or post anything; desktop visual/keyboard checks use saved known geometry/focus, without guessing unobserved focus behavior.
2. Confirm Delete once: queue/linked edit buffer disappear and stay absent after reload, with no post or resurrected draft. A stale session cannot send/delete that deleted queue or restore it; rejection remains recoverable through read-only refresh.
3. Confirm Send Now once: exactly one message with exact author/channel/content/blocks appears, queue disappears and no independent ghost draft remains after reload. A committed response loss exposes uncertainty without automatic retry; read-only recovery finds one post and no resurrected queue. Duplicate-action checks must use guarded controls or existing backend repeated-call evidence, not risk an unintended second post.
4. Preserve the existing documented clone working-copy contract (`packages/chatter/SPEC.md`): Send Now posts the queued snapshot; unchanged linked copies are consumed, while a changed autosaved edit buffer detaches as a recoverable compose draft. The changed buffer must appear through authoritative Drafts state without a hidden-until-reload gap. This is an existing internal state contract, not a claim about unobserved Slack working-buffer parity.
5. Reuse current atomic/access/world backend evidence on unchanged modules, independently observe UI confirmation/no-write/persistence and correct cross-view state, and clean only owned posts/drafts/queues/sessions. No due delivery or whole-V2 claim follows.

Fresh initial review used frozen `runtime-r5.json` on owned ports 5310/8890. Distinct source-labeled confirmations, Delete Cancel / Send Now Escape no-write preservation, confirmed deletion and stale-session Send rejection passed. It FAILED the documented changed-working-buffer contract: normal Send Now posted the original snapshot once and detached the newer rich draft on the server, but the UI showed Drafts (0) until reload. Delete's DOM focus also lacked a visible ring. First repair changes successful action reconciliation from queue-only refresh to the existing guarded queue+compose refresh, and adds a visible focused-Delete outline using the existing house focus color. New frozen `runtime-r6.json`: `6a3378b2d961b0167f80c71dae7a9e9bf3e82b7556c2436ec5e3b49aad73f9a0`. Original failures and blocked cases remain in `queue-20261108/v2-06-actions.json`; targeted review must close changed-buffer immediate recovery, committed-response loss/no-auto-retry, unchanged-buffer consumption and the visible focus repair. Existing unchanged-backend repeated-dead-queue Delete evidence is reused narrowly instead of redundant mutation checks.

The first targeted r6 recheck VERIFIED immediate editable same-UUID changed-buffer recovery without reload, exactly one original author/channel/text/blocks post, committed Send Now response-loss uncertainty/no-auto-retry, unchanged-buffer consumption, and visible Delete focus. Independent static review found a separate failure-owner issue if Scheduled unmounted before the compose read failed. The r7 refinement retains refresh errors on the surviving hook and exposes Retry through App; Retry uses the guarded authoritative merge, not initialization/map reset. Frozen `runtime-r7.json`: `c34579b4eb3288366d40033612228dfafec5f42110255c7606cbda34a8bd59a1`. Static recheck passed; native Edit/unmount/held-read-failure/Retry preserved newer autosaved text and unchanged queue. The reviewer marked still-unsaved local buffer preservation and detached-draft Retry as not dynamically proven; a final narrow fault check is pending, not assumed passed. Parent rehashed all 53 frozen files unchanged after that batch.

Final r7 targeted checks closed both remaining gaps: an actually unsaved local entry (server still old text/revision) retained its newer text/save warning and disabled sends through failed-read/Retry; then the combined Send Now / detached-draft / separate-unsaved-entry boundary also passed. Native Send Now posted one original, held/failing read survived navigation, explicit Retry preserved the dirty control and exposed the separate latest editable same-UUID detached draft without reload. Fixture setup in that final case used explicitly labeled owned API writes; the edit/send/recovery evidence used native UI. Original BLOCKED/FAILED findings remain retained, superseded only by named rechecks. No exhaustive race, database-wide snapshot, exact source color/font or whole-V2 claim is made.

Final snapshot `c34579b4eb3288366d40033612228dfafec5f42110255c7606cbda34a8bd59a1` matched all 53 frozen files and current application sources (apart from the documented port override). Raw UI receipt: `queue-20261108/v2-06-actions.json`; independent static rechecks: `v2-02-refresh-code.json`. All reviewer fixtures/sessions were cleaned. Parent then SIGTERM-stopped only verified-owned PIDs on 5310/8890 and confirmed those ports free and the exact owned database removed; `queue-20261108/cleanup.json` records that check. Unrelated services and source authentication were untouched.

### `V2-07` — VERIFIED: bounded due delivery

Earlier saved source scheduling evidence explicitly did not observe delivery when due. The missing reference case, now completed below, was: one approved synthetic future message remains queued with no early post, reaches its observed due boundary, appears once at the exact destination, and leaves Scheduled after settled navigation/reload; clean only that fixture. Do not infer this UI outcome from the clone scheduler or historical backend tests.

After capturing that missing authorized reference, fix the exact clone acceptance cases before implementation: schedule owned channel/self-DM/thread targets; advance only the owned deterministic clock to just before due (no posts), cross the boundary (one exact-target post each), reconcile queue/draft/history after reload, and repeat processing without duplicate delivery. Keep author/content/blocks, access/world isolation and documented changed/unchanged working-copy contracts explicit. No source timezone/DST/API behavior is guessed.

The earlier 120-minute allowance ended before this reference could be captured; that batch made no due-delivery claim and retired its world. A new 120-minute continuation (04:11–06:11 IST) is now approved. Source space 42 was still delegated to the user, so no content/takeover occurred until the user explicitly approved handback; takeover then succeeded on the same authorized channel without reauthentication or profile switching.

Fresh reference cases and baseline are fixed in `queue-20261108/v2-07-source.json`. Source Scheduled was empty, the channel composer blank and only the preserved group fixture remained in Drafts (1). Exactly one own bold `Replica due delivery V207-1108-0430` was natively scheduled for Today 04:30 Asia/Calcutta (2026-11-07 23:00 UTC), UUID `dfb4a583-2634-4214-b046-e03bc2c0f6df`; it subsequently delivered at the observed due boundary. No source clock was changed. Restricted queued snapshot/capture are `v2-07-source-queued.txt/png`; source viewport remains its original 888×975/DPR2, not a pixel-parity pair. No new source browser/task space was created.

Clone acceptance fixed before implementation: native rich channel/self-DM/thread fixtures share an identified future boundary; before due, clock processing changes no messages; crossing due delivers once with exact author/destination/body/blocks/parent, clears queue and consumed drafts, and preserves separately changed edit buffers. Reload/reopen must reconcile authoritative lists/history. Processing again at the same clock and after another small advance must not duplicate posts. Applicable auth/world boundaries use current unchanged core evidence plus an owned isolation control. This task does not invent source API, subsecond delivery or DST behavior. Inspect the existing explicit-clock core rather than rebuild it. Independent acceptance starts only after the source due case settles and is saved.

**Source due reference OBSERVED (04:34 IST):** at 04:25:47 the exact queue row still existed and the fully inspected small channel timeline had zero matching posts. At 04:30:01.237 the live Scheduled row/count disappeared and the empty state replaced it. Native channel navigation showed exactly one Srijan post, timestamp `1794092400.993569` (04:30:00), exact body and `<b data-stringify-type="bold">` rendered at weight 700; reload retained the same single timestamp/body. Returning to Scheduled after that reload still showed empty and preserved Drafts (1). Raw source JSON includes every timestamp/identity and rich-render receipt; queued/before-due/delivered captures and snapshots are saved alongside it. These are functional source observations, not matched clone pixel acceptance or source API assertions.

**Source cleanup:** native Delete confirmation contained only the exact own body/timestamp. Its removal was confirmed, original join event and unrelated group draft remained, channel composer was blank, then source `handOff()` completed. No source browser/profile was closed or reauthenticated. Fresh independent UI and core reviewers now verify the fixed cases against this reference and `runtime-v207.json`: new frozen `.local/chatter-ui/queue-20261108b-runtime`, all 53 files unchanged (`c34579b4…`), fresh owned world and PIDs 46120/46121 on 8890/5310. No application changes were needed before review; the independent results follow below.

**Independent clone acceptance VERIFIED:** `v2-07-ui.json` records native rich channel/self-DM/thread scheduling to one exact world boundary. Complete Message snapshots were unchanged at due minus one second; crossing due created exactly three posts, each with exact author/body/blocks/destination and retained thread parent, without leaking a reply into channel roots. The unchanged linked edit was consumed, changed rich DM edit detached under its same UUID and reopened as an editable ordinary draft, and unrelated engineering draft survived. Scheduled/Drafts/history/thread counts reconciled after settled navigation/reload. Reprocessing at zero and five seconds added nothing. All 53 files matched before/after.

Independent `v2-07-core.json` records 4 focused existing backend PASS cases and one two-world stdin probe covering due-minus-one, exact-boundary delivery, concurrent/zero/repeat processing, rollback, working-copy contracts, queue scrubbing and same-user cross-world isolation; all owned probe/test worlds were removed. Its first bold-text expectation mismatch was a probe error, retained alongside the corrected PASS, not an application defect. No relevant static issue was found.

A targeted native stale-due Send Now confirmation also PASSed: due post remained exactly once and complete Message/queue/ordinary/compose snapshots did not change; stale actions became blocked and Refresh/reload recovered an empty queue without resurrecting a draft. The native HTTP body was not captured; a separate read-only call to the same pending-row guard returned `scheduled_not_found`, explicitly not a wire-capture claim. Original multi-target checks were not rerun for this targeted recheck.

**Integration and cleanup:** parent checked saved transitions/capture hashes, all 53 files and current app sources except the documented port override, then read live SQL to confirm prior posts unchanged, one additional stale-check post only, pending queue0 and exact working-copy/control drafts retained. `v2-07-integration.json` records this and exact cwd/command checks before SIGTERM of owned PIDs46120/46121. Their exact database was confirmed absent and ports5310/8890 free. Frozen runtime retained but connection retired; reviewer spaces47/48 finished and source42 remained handed back. No app change, frontend suite/lint/typecheck/build, commit or unrelated service change occurred.

**Retained discovered requirement:** in-place Scheduled does not yet auto-remove delivered rows; settled navigation/reload and stale-action safety passed, but realtime removal parity did not. Keep this explicit under V3-01 and V2-16 rather than invent polling in V2-07. No source API/DST/human/group-DM/whole-surface pixel or whole-V2 acceptance is claimed.

Newly observed while opening the required source menu: on Sunday Nov 8 the menu offered only Monday 9 AM and Custom time (no duplicate Tomorrow/Monday). Retain this as a V2-08 menu-boundary child requirement, not an implicit exclusion or a premature V2-07 repair.

### `V2-08` — child inventory, reference/contract gates fixed before changes

Proceed one child at a time; retain the distinction between observed source UI and the explicit clone-only contracts in `packages/chatter/SPEC.md` (scheduled-message core/private adapters). Existing backend implementation is not itself source evidence. No account preferences, memberships, archive state or source clock may be changed to manufacture a reference. Use owned clone database fixtures only for those contracts.

| Child | Fixed cases and evidence | Current gate |
| --- | --- | --- |
| `V2-08-M` | Sunday source menu has Monday 9 AM + Custom only; Saturday saved menu has Tomorrow 9 AM + Monday 9 AM + Custom. Reproduce duplicate on a fresh clone; smallest shared-menu repair, native Sunday and Saturday labels/roving keyboard/Escape, Monday quick choice exact next-day 09:00 in account zone, single queue after reload/no immediate post. | **VERIFIED**, original FAILED retained. Native Sunday/Saturday, keyboard/focus, narrow usability, exact rich quick-choice UTC queue/reload/no-post and cleanup passed; parent checked live state/capture/all53 hashes. `v2-08-menu.json`, frozen `8a9f1ed0…`. |
| `V2-08-M2` | Source after one custom future schedule retains a recent custom quick slot: Sunday menu shows Tomorrow6:07AM + Monday9AM + Custom, observed after the queued-fixture reload and subsequent deletion (no post-deletion reload tested). Do not equate this with duplicate default Tomorrow9/Monday9. Observe retention/replacement/expiry before implementing. | `v2-08-recent-source.json` now records authorized native cases: persisted absolute recent custom after full reload/deletion; customTomorrow10:11 then reschedule10:19 replaces it; quickMonday9 does NOT replace custom; choices sorted chronologically (Monday9 beforeTomorrow10:19, but priorTomorrow6:07 beforeMonday9). CustomToday08:45 producesLater today08:45, confirmingfullDateTime nottime-of-day; its quickchoice queued exactToday08:45. All4 own queues andcanarycleaned, groupDraft1/originaljoin/blankchannel preserved; sourcehandedback08:23. Source freshreload offered the recent slot with220seconds remaining at08:41:19, then omitted it62seconds after its time at08:46:02, with no tomorrow rollover; exact-second threshold unclaimed, no sourceclockchange. All queues/canaries stillclean, groupDraft1/originaljoin/blankchannel confirmed and sourcehandedback08:46. Three-file persistence/DTO/shared-menu implementation frozen in h `2010b6ca…`; backend58checks and finalstaticPASS. Initial native custom/reschedule/delete/default/recent-keyboard/reload/near-expiry cases passed, but reviewer did not inspect exact rich fields while queues were pending: initialPARTIAL preserved. Parent independently verified the ORIGINAL canonical14Message baseline, zero queues/compose, empty drafts and53/51hashes. Targeted native custom and recent queues now have exact pending rich blocks/author/canonical text/Nov9 04:41UTC/revision0/single-row/reload evidence; canonical14Message hash and cleanup intact.888/390CustomCancel reachable/preserving, but focus landsBODY (no restorationPASS). Two narrow pointer opens missed without event-time evidence; a fresh settled diagnostic then captured correct nativepointer events hitting the enabled in-client button and opening menu, Escape restoredtrigger. No cause/fix or universal reliability claim; Saturday fallback now passed. Independent repeat stopped on cycle2 miss: clientwidth changed390→375/trigger x340→325; only pre-loop geometry had been checked, actual missed-event path unrecorded, so not a qualified per-click-settled result or diagnosed cause. Parent independently captured3native trusted-event cycles with per-click frames, all opened/Escape restoredfocus (`v2-08-parent-pointer-trace.json`), canaryclean/space66finished. Independent event-traced replay also missed despite stable pre-click frames. A final diagnostic captured the mechanism: pointerdown hit the button, but before mouseup client width390→375 moved its x340→325; mouseup/click instead hit `div.rich-actions.composer-actions`. Original overflow origin remains unknown. Temporary `html` scrollbar-gutter reservation passed3cycles and was restored. Parent added only `scrollbar-gutter: stable` (no clipping/hiding), retired H with full baseline/hash/ownership/drop proof, and deployed fresh I `17dcfc8a…` (only style.css differs from H, backend unchanged). Fresh I `17dcfc8a…` now independently passed3settled390native pointer cycles with trusted mouseup/click on button and stable observed geometry,888CustomCancel preservation, rich custom pending-row/reload and recent quick exact sameUTC/single-row/reload/deletion. Static PASS; parent verified53frozen/51current hashes, canonical14Message baseline, zero pending/compose and empty drafts. **VERIFIED_BOUNDED_TRANSFER** combining source/H backend+workflow/rich equality evidence with fresh I mitigation regression. Original misses remain; no original-overflow-origin, universal reliability, modal focus-restoration, actual trained-agent-transfer or whole-accessibility claim. Exact H/I PIDs/worlds retired, ports free; only new owned worlds may be used next. Sourcecross-targetscope/otherweekday rules unobserved. |
| `V2-08-P` | Saved source Today late-evening options start in future at quarter-hour intervals; earlier dates/previous month disabled. Typing past 1 AM then Enter does not apply a past selection; blur retains the valid selected 11 PM and shows no false server-validation claim. Cancel/no posts/queue, exact saved draft after reload. | **VERIFIED bounded:** `v2-08-past.json`, existing code unchanged. Native4future options/disabled past dates/month, typed-past Enter unapplied/blur11PM/no false error, rich cancel/reload/reopen/control preserved; queue0, complete14Message snapshot unchanged and all53 final hashes match. Initial SQLAlchemy-vs-SQLModel setup mistake closed without commit, then exact clock rechecked. No true-past/filter/Date-field parity inferred. |
| `V2-08-E` | Newly observed coupled Date/time application: numeric/ISO/English dates apply on Enter/blur; invalid/relative text retains prior date; whole selection clamps to now+5min/now+120days; calendar outside dates/months/years disabled. Future nonquarter time6:07 applies and persists; invalid/past/too-near text retains prior valid time. Exact own rich queue/reload, cancel/draft preservation, focus and narrow behavior. | Source `v2-08-source-edges.json` OBSERVED and cleaned (one valid typedDate/nonquarter schedule only). Original `4e4193f5…` FAILED wrong-time submission and field-overlap geometry; both original reviews retained. R1 `4ad282c3…` fixes Date-group exit commit, UTC component parsing, empty-Time editing and whole-field anchor. Independent original wrong-time recheck now queued exactNov10 06:00 rather thanToday; rich/reload/reschedule-Cancel/core checks and static pass. Targeted narrow Cancel, true popup-open Escape, exact rich/control preservation and two settled reopenings passed. **Settled no-overflow FAILED:**390px viewport ->375px client/395px scroll over20frames; a rapid click during viewport-width change also missed. Final diagnostic proved Grammarly contributes editor overflow237->222, but removing only its hosts did NOT remove document overflow; exact styles restored. No sole-cause claim or CSS cover-up. All original/targeted results retained, That batch remained PARTIAL. Focused source followup proved actual Time query/focus for past/malformed/+2min retention (no submission). **Latest08:16: VERIFIED_BOUNDED_TRANSFER** under explicit user tolerance: fresh identical f-runtime native3narrow cancel/reopen cycles and888↔390 transitions passed without reproducing prior rapid miss; one exactrichNov10 06:07/00:37UTC queue/reload/control check passed. Native reschedule Cancel passed at390/888 after standard row-hover action reveal; full queued row unchanged. Original unrevealed-click timeouts retained, exact cause not asserted. Parent verified53/51hashes, full14Message baseline, zero pending/compose and empty own drafts in `v2-08-entry-transfer.json.parent_integration`. No actual model-training experiment, sourceAPI/DST/pixel/hardware acceptance. |
| `V2-08-T1` | Malformed public `post_at` (bool/fraction) rejects `invalid_time` without queue/messages. | **VERIFIED clone contract:** existing validation case plus targeted complete Message/queue rejection snapshots; `v2-08-time-contract.json`. No live-source API claim. |
| `V2-08-T2` | Equal/current/past `post_at` rejects `time_in_past`, valid future accepted. | **VERIFIED clone contract:** NOW/NOW−1 rejection, full unchanged snapshots and valid-future checks; same receipt. |
| `V2-08-T3` | Exactly 120 days accepted; +1 second rejected, no mutation from rejection. | **VERIFIED clone contract:** exact120days accepted/+1s rejected with full rejection snapshots; same receipt. |
| `V2-08-T4` | At most30 pending in a sliding <300-second channel window; 31st rejected and exact300-second boundary allowed. | **VERIFIED clone contract:** 30/31 cap and exact300s boundary; full rejection snapshots. Same receipt; no source fixture flood. |
| `V2-08-Z` | Date/time interpreted in persisted account zone rather than browser/host zone; queue exact UTC instant, local label and reload stable across local-zone change. | **VERIFIED bounded clone contract 10:44 IST.** No app change. One fixed checklist, parallel code/backend and Ego reviews:47 backend checks passed; native NY Dec1 10:11 saved15:11UTC with exact saved rich draft/author/target/revision0. Browser Honolulu→UTC preserved NY label/full row. Owned account Tokyo displayed Dec2 00:11 with the entire row unchanged; NY restored. Native exact-row deletion and cleanup passed. Reviewer Z5 canonical-digest gap is preserved and closed by parent SQL row_to_json newline checksum: original14Message hash7997349f…, full control draft unchanged, pending0/compose0/Generalempty,53frozen/51current hashes. One pre-hover More actions interception resolved by standard accepted row-hover reveal; no gutter cause claimed. Receipts in `queue-20261108-z/{acceptance,code,ui,integration}.json`; source zone-caption evidence reused, no source settings/API/DST parity inferred. Time≈reference1m, implementation0m, setup+verification11m wall (reviews overlap), repeated work0.5m. J was subsequently retired with exact ownership/world/template proof before the DG backend repair. |
| `V2-08-DG` | Nonexistent DST local time rejects `invalid_time`; draft/message/queue unchanged. | **VERIFIED bounded clone contract 11:16 IST.** Checklist fixed in `queue-20261108-dg/acceptance.json`: native NY Mar14 2027 02:30 rejects invalid_time with complete saved-state equality; one related valid03:30→07:30UTC rich queue/reload check; preserve malformed-date invalid_arguments, canonical14Messages/control and own cleanup. Original focused reproduction FAILED: helper returned invalid_arguments for the gap. One-line shared helper repair now raises invalid_time for this branch only; malformed input keeps invalid_arguments. Strengthened existing backend test passed; SPEC clarified. All3 callers checked, no frontend change. J retired after baseline/owner/drop/template checks. Fresh K `5a4b489e…`/53files differs only in scheduled_ui.py; First parallel review:39 backend checks passed, but native DG1/DG3 FAILED. The UI treated definitive invalid_time as uncertainty and left Schedule disabled after correcting to03:30. Full five-table rejection snapshot and cleanup passed. Original failures remain in code.json/ui.json. Parent repaired only typed invalid_time propagation, shared hook locks, modal correction state and reschedule handling; unknown outcomes remain blocked. K retired with ownership/drop/template proof. Fresh L `6cfd8b1d…` changes five frontend files only, backend unchanged. Repeat only the failed recovery case plus one real response-loss safety check; passed backend/Z/M2 cases are reused. L native recovery and the committed-response-loss safety regression passed; backend39checks reused. Static review then found a separate action/refresh boundary: a typed error from post-success refresh must not count as a mutation rejection. Added only a local completed-action guard. L retired with exact owner/drop/template proof. Fresh M `35d7fc2d…` differs only in that guard; scoped static PASS in code-r2.json. Both targeted native phase cases passed: gap reschedule keeps full row/modal and permits correction; one confirmed reschedule then metadata invalid_time blocks all four stale controls. Manual Refresh restores exact committed UUID/body/time/revision1 without another committed write. Parent verified53frozen/51current and test/SPEC hashes, canonical14Message checksum, exact control, pending0/compose0/Generalempty. Composite acceptance in integration.json reuses unchanged K39backend checks, L native General/rich/reload/response-loss evidence and M phase evidence; no broad replay. Compose recovery is code-reviewed, not natively exercised. Approximate time: reference0m, diagnosis/implementation11m, verification/setup16m, targeted repeat5m (reviews overlap). M remains owned/live for DF. Explicit private clone contract only; source DST/error-code parity remains BLOCKED. No source setting or clock change. |
| `V2-08-DF` | Ambiguous DST local time selects fold0, preserving one exact instant through queue/reload. | **VERIFIED bounded clone contract 11:23 IST.** No app change. Parallel native and backend reviews used one fixed checklist: native NY Nov7 2027 01:30 saved fold0 05:30UTC1825565400, not fold1 06:30UTC1825569000. Exact saved rich author/body/blocks/target/revision0 and full row survived reload.41 backend checks covered both saved-draft adapters. Parent verified53/51+test/SPEC hashes, canonical14Message checksum, exact control and pending0/compose0/Generalempty. Receipts: `queue-20261108-df/{acceptance,code,ui,integration}.json`. Passed DG/Z/M2 cases were not repeated. Only owned clock advanced Feb1→Oct1 2027 after pending0. Expired-object empty-dict fixture serialization corrected by fresh read before review; no data write/reset or app defect. Approximate time: reference0m, implementation0m, verification/setup6m, repeated setup0.5m (reviews overlap). Source fold policy remains BLOCKED, not guessed. |
| `V2-08-A1` | Destination archived between enqueue/due: no post; failed owned row retains body and `is_archived`. | **VERIFIED bounded backend clone contract 11:33 IST.**25 focused checks on one own world: rich pending payload captured, destination archived afterward in a fresh session, due row failed/is_archived/revision1 with every body/author/blocks/owner/target/time field retained and null posted_ts; canonical14Messages/control unchanged. Zero advance left full row/messages/control identical. Parent independently compared payload delta and verified own world absent, template and53/51+test/SPEC hashes unchanged. No app change, browser or main runtime. Receipts `queue-20261108-a1/{acceptance,code,integration}.json`; approximate reference0.25m, implementation0m, verification2m, repeat0m. Source failed-row UI unknown. |
| `V2-08-A2` | Membership lost before due: no post; failed row/error/body retained without leaking another owner's queues. | **VERIFIED bounded backend clone contract 11:39 IST.**34 focused checks: only Ana membership removed after enqueue; due Ana failed/not_in_channel/revision1 with every payload field retained and null posted_ts. Ben's future full row stayed unchanged; Ana projection empty and Ben projection own-only. Parent independently compared full rows, messages/control and zero-advance snapshot, plus hashes/template and own-world absence. No app change or browser/main runtime. Receipts `queue-20261108-a2/{acceptance,code,integration}.json`; approximate reference0.25m, implementation0m, verification2m, repeat0m. Source membership/error UI unknown. |
| `V2-08-A3` | Author deactivated before due: no post; `account_inactive`, body retained, authentication rejects further writes. | **VERIFIED bounded backend clone contract 11:46 IST.** Only cloned author deactivated after rich queue; due row failed/account_inactive/revision1 while exact payload/time/null posted_ts retained, no post, zero-advance full snapshot unchanged. Legacy/compose writes returned documented HTTP401 Unauthorized; public post returned account_inactive; all five full-model snapshots unchanged. Parent's original A3.3 checklist wrongly required the public JSON code on private routes. Original FAIL/checklist/probe retained; `scope-correction.json` cites pre-existing SPEC/auth guards, corrects that expectation, and reuses saved evidence without app change or rerun. Parent verified payload delta, snapshots, hashes/template and own world absent. Receipts `queue-20261108-a3/{code,scope-correction,integration}.json`. Approximate reference0.5m, implementation0m, verification2m, repeated expectation review1m. Source account changes prohibited and source UI unobserved. |
| `V2-08-R` | Missing source outcomes: truly applied invalid/past or beyond-horizon server submission (Date clamps/Time prevents selection, so not fabricated), unobserved weekday/day-rollover rules, recent-custom cross-target/weekday scope and precise expiry threshold (bounded retention/replacement/expiry now observed in M2), full Date/Time grammar/filter behavior, DST policy and failed-delivery/access-change UI. Actual observed Date semantics/future arbitrary-minute time are now saved under E. Enumerate unavailable cases instead of mapping generic clone errors to invented source behavior. | **PARTIAL/BLOCKED 12:00 IST; bounded R1–R4 reference PASS.** Source Tomorrow2026-11-09/focused00:00 showed midnight and quarter-hours through visible4:30AM; native selection committed12:00AM, then Cancel. One own Today11:57canary was queued once and deleted/proven absent at11:49:40 BEFORE waiting. Recent choice remained offered at device-clock11:56:58.112 (1.888s before target) and was omitted at11:57:02.168 (2.168s after), across6 native menu openings, never clicked. These read observations tighten prior220s/62s bounds, not exact-zero/server-clock proof. No app change. Own observer cleared; Scheduledempty, blank composer/no modal/own text, original join/history and unrelated groupDraft1 preserved; source42 handed back without closing user tab before parent acceptance. Parent checked raw samples/filter/deletion/final artifacts; `queue-20261108-r/{source,integration}.json`. Approximate saved-reference audit3m, live reference/natural wait11m, implementation0m, verification included, nonmutation entry/ref correction1m. Cross-target/other-weekday/DST/access/server-error and unobserved entry/filter gaps remain explicitly unavailable; no invented exhaustive grammar requirement. V2-09 not advanced. No source settings/API/token/access/clock changes. At05:10 user newly authorized “do as many checks as u need” for Date/invalid-time reference checks and own-fixture cleanup; source42 may be reclaimed for that scope. No reauthentication or account/channel settings changes authorized; DST/access-state source behaviors remain unavailable without appropriate safe evidence. Parent V2-08 remains partial while required reference gaps remain. |

**M2 progress08:43 (NOT UI acceptance):** source recentLater today08:45 remained visible at08:41:19 with220seconds remaining, after fresh reload. Thus the custom modal's5-minute clamp is NOT the recent quick-menu eligibility threshold; no near-window submission was attempted. Own canary cleared, blank composer afterreload/no ownposts, source handed back. Post-expiry still pending. Independent backend-only g-stage `fd64901b…` passed58 focused assertions: both custom adapters, rich/thread preservation, full queue/compose/draft/Message/WorldMeta rejection snapshots, persisted replacement/deletion retention, linked body update noninterference, user/world/auth isolation and public scheduling noninterference. No backend defect found; probe setup mistakes and all generated-world cleanup retained in `v2-08-recent-core.json`; sole template/all53hashes unchanged. Its no-flag direct-reschedule checks are private adapter checks, NOT evidence for native new-message quick enqueue; that remains in final UI acceptance. Backend snapshot stays immutable, no g services/main world exist; f is still the sole live owned runtime.

**M2 deployment08:58:** final h-runtime `2010b6ca…`/53files, PIDs49658/50946 on8890/5310, NEW world atNov8 05:14 Asia/Calcutta, initial14Message baseline/zero drafts/queues/recent. All backend files identical to immutable independently checked g; only shared menu differs. Final independent static review PASS in `v2-08-recent-code.json`; native UI reviewer owns current fixtures/clock and is still running. Parent retired f only after53hash/full14Message/zero-pending-compose/empty-draft and exactPIDcwd-command checks; backend automatically dropped its exact world, ports freed, sole template unchanged (`v2-08-recent-integration.json.previous_f_retirement`). Unserved missing-proxy-env and incorrect literal SQL-table setup attempts are recorded and corrected without app changes; no acceptance attributed to startup readiness. All oldworld URLs forbidden; only h current connection valid. g has no main world/services. Keep h frozen during review; source42 remains handed back.

**M2 fixed clone acceptance (08:40; source near-window/expiry still pending):** native fresh Sunday/Saturday fallback and keyboard/Escape remain intact; customTomorrow10:11 rich queue/reload exposes the chronologically sorted recent choice, native reschedule10:19 replaces it, defaultMonday9 does not replace it, and deletion/reload retain it. CustomToday08:45 must exposeLater today08:45 and recent quick choice must queue exactToday08:45, not tomorrow. Source08:41/08:46 native observations must determine eligibility/expiry before its frontend guard is implemented; compare clone after fresh authoritative clock/reload, not claim an in-place real-time clock fix. Verify390/888 native reachability and one native keyboard quick choice, no immediate posts, full14Message hash/control draft unchanged, and exact own queue/draft cleanup. Private backend checks cover both draft/compose adapters, atomic malformed-option and stale/foreign rejections, user/world isolation and public-API noninterference; these do not establish source API or cross-target preference scope. Only the final identified frozen UI runtime can accept M2.

**M2 closeout09:59 — VERIFIED_BOUNDED_TRANSFER:** Final I snapshot `17dcfc8abfa09bcd052b5c0dd18705da81e7d2d14639c44fd1c272a16796a35c` differs from H only in style.css. The gutter reservation is a layout-shift mitigation, not clipping or a claim to know the original overflow source. Independent native 390×844 cycles had all trusted releases/clicks on the trigger; desktop888×975 CustomCancel preserved the draft. Native custom Nov15 10:11 Asia/Calcutta and recent quick each produced one exact pending row after reload at `1794717660`, then were deleted. I inspected the rich custom pending blocks; separately captured saved-draft equality remains H evidence, not a new I equality claim. Full receipts: `v2-08-recent-gutter-ui.json`, `v2-08-recent-gutter-code.json`; original H partials/failed traces/A-B diagnostic retained. Parent independently checked all53frozen/51current-source hashes, canonical14Message hash `7997349f…`, zero pending/activecompose, empty legacy drafts and expected own clock/preference. H and I exact PIDs were SIGTERM only after command/cwd checks; both exact databases absent, owned5310/8890 ports free, sole ready template unchanged (`v2-08-recent-integration.json.parent_final_i`). No owned runtime/world remains; **all prior world-url files are retired and forbidden**. Source42 remains handed back since08:46 with prior own fixtures cleaned. ModalCancel BODY focus, overlay/unsupported-browser limits, unobserved source scope/expiry threshold/DST/API parity and in-place freshness remain gaps. Stop before10:03; next bounded child is Z, then DG/DF/A on fresh owned fixtures, not V2-09. No frontend suites/lint/typecheck/build/commits or unrelated service resets.

**V2-08-M implementation episode:** a fresh owned Sunday 04:18 Asia/Calcutta world reproduced both Tomorrow9 and Monday9 in the same menu, unlike the saved source's Monday-only quick choice. All callers of shared `ScheduleButton` were checked. The minimum repair wraps only Tomorrow in `addDays(today,1) !== monday`; date arithmetic, queue payloads, keyboard handling, menu styling and other callers remain unchanged. No new helper/state/dependency or frontend test/tooling was added. The primary repro browser finished before replacing that one frozen file; all53 files are identified by `runtime-v208-menu.json`, backend unchanged. Fresh independent review now VERIFIED the child: Sunday Monday/Custom only; Saturday all3 choices; native Home/End/arrows/Escape focus, custom cancel and390px usability; one rich Monday queue at Nov9 03:30UTC (09:00 account zone), then after own queue cleanup/forward clock advance one Sunday queue at Nov15 03:30UTC via Saturday's Tomorrow choice. Both survived reload with exact author/target/content and no immediate Message change. The immediate read racing the second write was settled without retrying mutation. General control draft/revision and complete14-message snapshot stayed unchanged; both own queues became scrubbed cancelled tombstones. All53 hashes matched before/after; parent independently checked live final state, control, capture hash and immutable code. Screenshot taken during resize is not a settled/matched geometry claim; settled390px DOM/usability checks passed. Reviewer50 finished; world/services retained for the next child. That runtime is now retired after exact cwd/command SIGTERM checks, removed-world/free-port verification and live14Message/control-draft audit (`v2-08-menu-past-integration.json`). Original entry runtime d is also retired with exact ownership/hash/14Message/zero-pending/zero-compose cleanup proof in `v2-08-entry-integration.json`. R1 runtime `queue-20261108e-runtime` (frozen `4ad282c3…`) is now also **retired**. At06:04 parent checked all53frozen/51current-source hashes, complete14Message hash `7997349f…`, zero pending/active compose, empty legacy drafts and scrubbed cancelled own queue. Exact cwd/command checks preceded SIGTERM of PIDs36028/36029; its exact database was confirmed absent,5310/8890 free and sole ready template unchanged. `v2-08-entry-integration.json.parent_final_r1` records this and verified capture hashes. Reviewer spaces54/55/57/58 finished; no current owned runtime/world remains. Never reuse any retired `world-url`.

Source42 was reclaimed only for newly authorized native Time-focus followup, then exact unsent fixture cleared, groupDraft1/originaljoin/blankchannel preserved and handed back again at05:50. The source still remembered the recent custom6:07 quick choice when last inspected; no account/storage/settings reset was attempted. This is saved pendingM2 behavior, not a claim that all hidden source preferences returned to baseline.

**Ceiling handoff:** stopped at the genuine unresolved narrow acceptance gate before06:11, not at a weakened PASS. On a fresh identified world, verify remaining narrow interaction reliability/reachability, including the rapid-click viewport transition, before accepting E or advancing M2/Z/DG/DF/A children. Per the subsequent user clarification, remaining overflow need not be eliminated if it does not obstruct transferable workflows. Preserve the functional R1 checks and original failures; no backend/dependency/test/tooling change or commit was needed. No V2-09+ advancement and no whole-V2/source API/DST/full-pixel acceptance.

**08:03 continuation:** user approved a new120-minute ceiling through10:03IST and scoped source42 takeover when missing reference blocks progress, with no reauthentication/settings changes. Fresh owned f-runtime is byte-identical to R1 `4ad282c3…`, PIDs93195/93196 on8890/5310 and a NEW matching-clock world. All retired connections remain forbidden. Independent targeted transfer-oriented review checks reachable Date/Time/calendar/Cancel/Schedule, repeated native cancel/reopen reliability, one exact rich narrow queue/reload/reschedule-cancel and unchanged controls/messages; it does not repeat pixel/no-overflow diagnosis or assume actual model-training transfer has been empirically proven. No app changes before this review.

**Subsequent user fidelity clarification:** acceptable UI differences are those that still let LLM agents trained on this mock perform the real-site workflows. Cosmetic mismatch and usable overflow are not blockers by themselves. For E, retain the historical no-overflow failure and diagnostics, but assess control recognition/reachability, workflow transfer and reliable actions instead of requiring zero overflow. The rapid-click miss remains an interaction question, not a waived cosmetic defect; E is not automatically promoted to accepted. No new execution ceiling or source-control takeover is implied by this clarification.

These children do not reopen completed V2-01–07 cases or silently establish source API/full scheduling acceptance. No V2-09+ advancement until the active scheduling edge requirements and genuine blockers are resolved or the user changes the queue.

## Required capability checklist

This checklist extends the canonical [whole-replica tracker](../README.md#whole-replica-scope-tracker).
No item below is an approved exclusion. Reference discoveries extend these
cases before acceptance; they must not be replaced by implementation-derived
expectations.

| ID | Observable acceptance cases | Status / evidence |
| --- | --- | --- |
| `V2.lifecycle` | Edit own channel/root/reply text; cancel without writes; reject other-author/archived/inaccessible writes; delete with confirmation/cancel; retain sanitized deleted-root threads and allow replies; update counts; stale reads cannot resurrect deleted content; reopen/reload; SDK/API validation and uncertain outcomes. | partial: existing text-only implementation; fresh 2026-11-07 focused backend regression 4 PASS at `582cc86`; independent final fidelity still outstanding |
| `V2.drafts` | Existing-channel, DM and thread drafts survive navigation/reload; list/open the correct target; editing/clearing/discarding never posts; successful send clears only its own saved draft; rejected/unknown sends preserve recoverable content without auto-resending; identity/private-channel/world isolation and reset; saving/read failures are visible and cannot overwrite newer edits. New-message recipient draft behavior must also be observed and integrated or remain explicitly incomplete. | partial: existing-conversation and separate New message drafts persist; reload, conflict recovery and atomic send-clear checks pass. Source group-name fixture coverage and complete visual/interaction acceptance remain open. See current continuation receipt below. |
| `V2.rich-compose` | Observe and implement formatting, paragraph/list/quote/code/link controls, emoji and user/channel mentions; send/edit/render/reload equivalent content in channel/DM/thread; keyboard/newlines/focus, cancel and invalid/unsafe content; public message contracts remain distinct from private display. | partial: saved source reference, shared rich UI and persisted blocks implemented; independent review found blocking block-transform, mention-placement and link-replacement defects. Repairs require fresh interactive verification; full fidelity is not accepted. |
| `V2.scheduling` | Schedule once, list/reopen/edit/reschedule/cancel, reject invalid destinations/times, deliver once on explicit clock advancement, preserve author/content and clear scheduled state; reset/isolation and API contracts. | PARTIAL: source channel/self-DM/thread, cancel-to-draft, Send Now and settled date/time controls observed. Public core, private draft adapters and frontend implemented; 21 focused backend tests pass. Live clone SDK checks pass; source API parity remains unverified. Bounded V2-01–V2-06 independently VERIFIED in the queue receipt above. V2-07 is independently VERIFIED for bounded due-delivery cases, with source and owned-world cleanup complete. In-place realtime queue removal remains explicit for V3-01/V2-16. Remaining scheduling edge cases, DST and full fidelity remain unaccepted. |
| `V2.forwarding` | Forward/share to allowed conversations with optional commentary; recipient search, multiple targets if observed, cancel without writes, inaccessible destinations, duplicate/unknown outcomes and cross-view/reload checks; retain source attribution/access semantics. | missing; reference survey required |
| `V2.outgoing` | Drafts/scheduled/sent surfaces show authoritative per-user state, correct sorting/empty states and channel/thread targets; cross-capability send/edit/discard transitions and keyboard/narrow states. | partial: existing-conversation and separate New message list/open/discard/counts connected; bulk selection connected; sorting fidelity, final visual/interaction acceptance, Scheduled/Sent and other source cases remain required |

### Rich composition continuation — PARTIAL, not accepted

The saved source reference covers inline marks, three heading levels, lists,
quote, multiline code, divider, safe links, semantic user/channel mentions, emoji,
edit prefill/cancel/save and settled reload. Source Enter sends even in lists/code;
Shift+Enter inserts a newline. Owned source messages were removed and the blank
channel draft restored. Restricted reference and cleanup receipts:
`.local/chatter-ui/verticals/02-message-lifecycle/rich-compose-reference-20261107/`.

Nullable JSON blocks now persist on messages, ordinary drafts and independent
compose drafts. Formatting participates in revision comparisons and atomic
send/consume. Private draft text remains visible authoring text; public sent text
uses a generated fallback. All channel, DM, thread, New message and inline edit
paths use shared rich editing/rendering components. Supported blocks, clearing
semantics, safe URLs and finite validation limits are documented in
`packages/chatter/SPEC.md`; this is not full Block Kit compatibility.

The native engine's nested-block, split-token and link-replacement failures are
retained as historical receipts, not accepted repairs. It has now been replaced
with pinned Tiptap/ProseMirror 3.33.0 transactions, selections and history. New
independent interactive reviews passed those four prior failures, list toggle-off
with siblings, mixed marks/paragraphs, Enter-send in lists/code and thread-picker
Escape. A subsequent history repair isolates toolbar/picker/link actions without
breaking grouped typing; native Undo/Redo restored heading/list, code/divider,
user-mention and link-replacement states stepwise.

Replacement-specific persistence review passed full-rich reload, format-only
changes, edit/cancel/save, thread versus ordinary self-DM drafts, same-recipient
independent New drafts, selective consumption and discard without ghost cards.
Targeted final review also passed nested quote paragraphs with newline/bold/link,
neutral pre/code paste, send/reload/edit-prefill/Cancel and amber self mentions in
draft, sent and edit views. Clipboard cases used labeled synthetic ClipboardEvent
through the actual handler, not native OS paste. These exercised passes do not
establish complete rich-compose acceptance.

Visual repair review confirmed the narrow paragraph menu stays inside 390px,
the desktop draft tail is visible, filled bullets, unhovered link decoration and
accessible code-copy icon/status. Clipboard read permission was denied, so copied
contents were not independently read back. Source/local narrow shell widths differ;
full wrapping/pixel fidelity is not accepted. Thread-specific source geometry,
custom/skin-tone emoji, complete selection/history/IME behavior and exact optional
metadata round-trip remain open. Source desktop font status was not consistently
settled, which also limits pixel claims. The final narrow fixture has no document
horizontal overflow and fits quote/code/Copy controls in the local 255px message
region; that is not source-equivalent wrapping.

The backend URL validator now uses the installed Pydantic URL parser, avoiding
acceptance of malformed ports/hosts that the browser cannot read. Ten focused
backend-only URL regression cases passed. After retiring only the owned rich
verification world and restarting its backend on 8884, a UI-created rich link sent
once and survived reload with one anchor and an empty composer. This is not full
SDK/API contract acceptance; services on unrelated ports were left untouched.

Existing private receipts, including failures, are retained under
`.local/chatter-ui/verticals/02-message-lifecycle/rich-compose-verification-20261107/`.
Current engine receipts are `structured-interactions.json`,
`structured-persistence.json`, `structured-visuals.json`,
`structured-history-final.json` and `structured-visual-final.json`; the initial
structured findings remain recorded alongside the targeted repair passes.
No new frontend tests, lint, typecheck or build were run. Historical suites below
predate these rich changes and do not verify them. V2 remains unfinished.

Source scheduling observation is separate and not implementation acceptance:
one owned future channel message was scheduled, edited, rescheduled, deleted and
confirmed absent after fresh navigation. The original unrelated draft remains.
The original clipped/dimmed calendar captures are superseded by the functional,
opaque settled `time-control-calendar.png` at 1440×900. Restricted evidence:
`.local/chatter-ui/verticals/02-message-lifecycle/scheduling-reference-20261107/`.
After fresh explicit user continuation, supplemental source cases passed:
cancel-to-draft preserves UUID/destination/body, Send Now requires confirmation,
and scheduling is available in a self-DM and thread. Owned queues, posts, replies,
roots and drafts were cleaned; the unrelated group draft remained. The time input
is a query: unmatched past text plus Enter did not replace the selected future
option, and blur restored its display. Nothing was submitted for this past-time
case, so no server rejection is claimed. API payloads/due delivery were not
captured. Historical ownership blockers are retained; reference space42 was handed
back after completion. Emulation was cleared but exact original viewport restoration
was not verified. No sign-in work occurred.

The scheduling implementation now has a deterministic explicit-clock public core,
private atomic draft/compose adapters, persisted linked edit buffers, and menus,
calendar/time dialog and Scheduled list/edit/actions. Twenty-one focused backend tests
passed, including same-UUID cancel/requeue with stale-revision protection,
consuming unchanged working copies versus recovering changed copies after delivery,
and clearing trusted thread metadata when a returned draft changes destination.
The pinned live clone SDK passed nine checks plus a separate UI-origin exclusion
check; this is not live Slack API parity. Independent browser review passed bounded
persistence and send-target cases but found a calendar crash, saved-edit cancellation
failure and visual discrepancies. Their historical repair batch ran on ports5305/8885. The current sequential
continuation independently VERIFIED bounded V2-01/V2-02 on owned ports5310/8890;
its exact snapshots, additional recovery fixes and targeted rechecks are recorded
above. Earlier failures and partial passes remain recorded, not overwritten. No frontend tests, typecheck, lint
or build were run; formatter write only. Scheduling and V2 remain PARTIAL.

### Current continuation — separate New message drafts, PARTIAL

New message drafts now have their own per-user UUID, recipients or channel target,
optional group-name proposal, exact text, CAS revision and persisted tombstone.
They coexist with ordinary drafts and other compose drafts for the same target.
Recipient-only and channel-only selections survive settled reload but do not appear
in the text-bearing draft list. Selecting/changing recipients creates no conversation,
membership or message. List/open/count/delete/cancel and fresh compose instances use
this same authoritative Postgres state, not browser storage.

Authenticated **private** `/ui/compose-drafts`, `/ui/compose-draft` and
`/ui/compose-send` are UI contracts, not Slack public methods. Sending validates the
exact saved payload and revision, then opens/creates the conversation, checks any
proposed group name, posts and consumes only this draft in one transaction.
Metadata events retain the existing message-before-name-event ordering. Failures
roll back all effects; conflicts and lost responses preserve recoverable local
content and never trigger an automatic resend. A confirmed send followed by failed
refresh keeps the current New message view read-only until reload.

Historical independent review reproduced two defects—metadata-only reload loss
and recovered recipients displaying the previous conversation's history. Both were
repaired and retested before the current visual-only verification policy. Ten
independent browser/SQL cases and an additional backend race/access check passed,
including same-channel ordinary/compose coexistence and selective send.
The source independently confirmed recipient-only/channel-only restoration,
separate same-target text drafts, selective delete/cancel and recipient-change text
survival across reload in the authorized **Srijan / Test** alternative account;
this is not a claim that the session is chaturchacha.

The following retained results predate the latest focus, cards/selection, modal
and textarea repairs. They have not been rerun for the current UI. **Current
verification is visual and interactive only; no more frontend tests are being
written or executed, and existing tests are retained.**

| Historical integrated check | Retained result |
| --- | --- |
| Complete repository Python suite | PASS: 604 tests, 17 existing warnings |
| Complete isolated SQL-backed browser suite | PASS: 127 tests, including 10 independent compose cases and the existing draft/lifecycle regressions |
| Frontend formatting, typecheck and build | PASS |
| Repository Ruff, mypy, ty and diff whitespace | PASS |
| Named compose draft send, rollback and name-race behavior | PASS locally; source group-name fixture verification remains required |
| Complete source/local visual, keyboard and narrow fidelity | Not accepted; current independent capture/findings remain part of the open checklist |

Retained historical command logs are indexed in
`.local/chatter-ui/verticals/02-message-lifecycle/compose-drafts-code-checks-20261107/manifest.json`.
Their exact historical dirty-tree snapshot was not retained in that receipt; log
hashes are not a current code snapshot. Earlier source observations are in
`.local/chatter-ui/verticals/02-message-lifecycle/new-compose-independent-20261107/manifest.json`.

The user confirmed the already signed-in Srijan's Palace and Test workspaces are
authorized references. Srijan's Palace was used without reauthentication: a New
message draft targeting the existing named synthetic group survived settled reload;
Edit-mode card clicks selected rather than opened a draft; Delete offered a centered
modal, and Cancel retained it. Only the newly created synthetic draft was then
deleted, with the pre-existing draft still present after reload. No source message
was sent. The visible profile name was Srijan; this does not infer the account's
email or equate it with another authorized identity.

Local interactive review confirmed recipient/name/text restoration, a named-group
send retained once after reload, separate same-channel compose drafts alongside the
ordinary draft, selective deletion/cancel, Enter-to-editor focus, and narrow Drafts
navigation. It found an inline, non-modal deletion confirmation whose selection
could change behind it, and clipped wrapped text at 390px. Repairs use native modal
dialogs with a frozen confirmation selection and content-sized composer textareas.
Independent interactive re-review passed modal background isolation, Cancel/Escape/
Close, selective deletion/reload and fully visible wrapped/multiline text (60/60px
and 126/126px client/scroll heights). It found initial focus on Close; a subsequent
focus-only repair explicitly focuses Delete after opening, which the coordinator
observed in both dialog variants. That last focus-only change was not independently
re-reviewed. Full Tab order remains unaccepted.

Screenshots, measurements, actual code hashes and the separate review receipts
are indexed in
`.local/chatter-ui/verticals/02-message-lifecycle/compose-interactive-20261107/manifest.json`.
These captures are not viewport/DPR-matched visual acceptance pairs.

All-human group-name proposal behavior, full Tab order/late-preview focus, card
timestamps, banner, sorting, shell geometry and remaining required source cases
are still unaccepted—not waived or a request for further sign-in/setup. V2 remains
partial; V3–V8 have not advanced. Owned disposable verification services were
stopped after capture; unrelated services/data and authenticated source tabs were
preserved. No commit was made.

### Historical existing-conversation draft baseline — PARTIAL

Code snapshot `10a4751f3476982cd9044d6186d09fbcef6dea2266a651ed63344aa12600c884`
includes tracked and untracked application/backend code and tests at HEAD
`582cc8693700a29708144006b0cec1a6f1a23be1`; the restricted manifest lists the
hashed files and commands:
`.local/chatter-ui/verticals/02-message-lifecycle/drafts-code-checks-20261107/manifest.json`.

- Added authoritative Postgres drafts keyed by user/conversation/thread,
  compare-and-set revisions and empty tombstones. Authenticated **private**
  `/ui/drafts`, `/ui/draft` and `/ui/draft-send` endpoints are not invented Slack
  public methods. The send endpoint commits the message and matching draft
  clear atomically; concurrent/stale sends cannot duplicate that draft.
- Integrated existing-channel, DM and thread draft load/save/reload with
  Drafts & sent list/open/delete/cancel. Errors preserve local text and offer
  explicit recovery. Per-target queues and edit generations protect newer
  typing; no automatic write retries. Draft saves may still be in flight when
  leaving/reloading; wait for Saving draft to finish.
- Repaired independently identified recovery-overwrites-new-typing,
  non-atomic-send/clear, and invalidated-thread-draft-discard defects. The
  independent reviewer authored and executed three additional browser/SQL
  checks for held recovery, held send response plus another tab's new draft,
  and lost atomic-send response. All three passed; this is not complete source
  or visual acceptance.

| Integrated final check | Result |
| --- | --- |
| Complete repository Python suite | PASS: 599 tests, 17 existing deprecation warnings |
| Complete browser suite in owned isolated SQL worlds | PASS: 117 tests, including 7 draft workflow and 3 independent adversarial cases |
| Frontend format, typecheck and build | PASS |
| Repository Ruff, mypy, ty and diff whitespace | PASS |
| Existing-conversation draft behavior and focused backend isolation/rollback | PASS for executed cases; not a claim of all possible races or complete episode/grader verification |
| New-message recipient drafts | FAIL / missing: still memory-only, not a separate durable draft |
| Source DM/thread and New message reopen/reload fidelity | UNVERIFIED |
| Matched visuals, full keyboard/narrow fidelity and full vertical acceptance | UNVERIFIED |

Existing regression assertions now distinguish intentional saved-draft writes
from forbidden message/other-table writes and independently inspect draft SQL
rows; draft state is not removed from the global snapshot. All owned check
servers were stopped and worlds cleaned up; pre-existing services were left
untouched. No commit was made.

**Reference access restored:** The user authorized Test workspace source access in
Ego taskSpace 13. A saved New message draft was observed reopening with its
channel and exact text after reload; see
`.local/chatter-ui/verticals/02-message-lifecycle/new-compose-source-20261107/manifest.json`.
The newer independent observations above cover metadata-only and recipient-change
persistence. No-recipient and multiple-human-recipient source coverage, group-name
behavior and complete fidelity checks remain unfinished;
V2 and all later verticals remain unfinished.

### Historical V2.drafts independent review — FAIL (before implementation)

Tested HEAD `582cc8693700a29708144006b0cec1a6f1a23be1`, with tracked
pre-review diff SHA-256 `95d63ab4ebf6421eefa8b1195cb45b4da28beaf7601684bfcb5d2df2e9d5c2b2`
(`git diff --binary`). This review adds documentation only; production files
remain unchanged. Restricted executable check and receipt:
`.local/chatter-ui/verticals/02-message-lifecycle/drafts-independent-review-20261107/manifest.json`.

| Case | Result | Evidence / remaining work |
| --- | --- | --- |
| Channel drafts across navigation without posting | PASS | Two distinct channel drafts restored in one running page; independent SQL message snapshots unchanged. |
| Channel draft across reload without posting | FAIL | In an isolated real HTTP/SQL/browser world, text stayed empty for five seconds after the channel loaded; SQL message snapshot unchanged. React composer state is in-memory (`apps/chatter-web/src/App.tsx:89`). |
| Existing channel navigation and focused lifecycle regression | PASS | Browser smoke passed; four focused backend tests passed, with ten existing deprecation warnings. |
| New-message recipient reload, DM/thread drafts, list/discard | UNVERIFIED | Source screenshot independently inspected showing separate new-message and channel rows; local persistence and remaining interactions not exercised. |
| Send-clear and late-response races, failure/conflict, access boundaries, reset/world isolation | UNVERIFIED | No draft persistence implementation exists to validate these paths; no independent adversarial checks for them were run. |
| Public `chat.postMessage` real-client contract and matched visuals | UNVERIFIED | No independent real-client contract run or matched local/source screenshot. Scratch symlinked dependencies also triggered Vite font allowlist errors, so its rendering is not visual evidence. |

The finding blocks `V2.drafts`, not just a visual gate. Implement durable,
authorized draft state and the required workflows before repeating independent
acceptance; do not treat this review or its narrow passes as V2 acceptance.

### Historical V2.drafts repair continuation — incomplete (before implementation)

No production repair was made. The confirmed reload failure remains open; the
independent browser test was not rerun. The focused lifecycle regression was
rerun with `uv run pytest packages/chatter/tests/test_message_lifecycle.py
packages/chatter/tests/test_ui_deleted_threads.py -q`: 4 passed, 10 existing
deprecation warnings. The tracked diff before this receipt was SHA-256
`1ba428f485fc7c3b353ae03857fb4562ea78a933b5f4f438d03afdf72825da59`
(`git diff --binary`); HEAD remains `582cc8693700a29708144006b0cec1a6f1a23be1`.
No independent acceptance or source/local visual comparison is claimed.

### Historical V2.drafts integrated re-review — FAIL (before implementation)

Tested HEAD `582cc8693700a29708144006b0cec1a6f1a23be1` with tracked
pre-review diff SHA-256 `718075ee5a2defb8684c1876c2e0172eb304f1ebfdb3bb1f97231133b9e51d57`
(`git diff --binary`). Only the tracker and this document were changed; no
implementation repair was present. Scratch frontend/backend sources were
compared to the tracked working tree, excluding the scratch port configuration.

| Case | Result | Evidence / remaining work |
| --- | --- | --- |
| Channel draft across reload; no unintended posts | FAIL | Independent Playwright check again found the editor empty after five seconds; SQL message snapshot unchanged. |
| Two channel drafts across navigation; no posts | PASS | Independent browser and SQL check passed within the same page session. |
| Existing browser regression suite | PASS | 107 existing cases passed in separate owned worlds; the added navigation case also passed. Combined run: 108 passed, one independent reload failure. |
| Chatter backend regression suite | PASS | `uv run pytest packages/chatter/tests -q`: 314 passed, 17 existing deprecation warnings. |
| Typecheck, build, formatting | PASS | Scratch frontend typecheck and build passed. Formatting passed after formatting the reviewer-only scratch test; the first run failed solely on that test's formatting. |
| New-message/DM/thread persistence and draft list/discard | UNVERIFIED | No implementation to accept; these required workflows were not independently exercised in this rerun. |
| Draft send-clear races, failures/conflicts, access and reset/world isolation | UNVERIFIED | Existing non-durable composer regressions passed, but do not establish persistent-draft semantics. |
| Public post contract via real client/server; matched source/local visuals | UNVERIFIED | No independent contract-specific or matched visual comparison was performed. |

Full receipt: `.local/chatter-ui/verticals/02-message-lifecycle/drafts-independent-review-20261107/manifest.json`.
No full V2 acceptance is implied.

### V2.drafts finite acceptance cases (pending)

- Save exact channel, DM and thread text independently; switch away, reload after hydration, and reopen the original target from Drafts & sent. A new-message draft with a selected recipient is a separate draft even when a channel draft already exists.
- Change or clear a draft, and select/cancel/confirm discard; verify list, count and empty state, and no message writes.
- Send one draft once and clear only that submitted version; rejected or uncertain sends retain recoverable content and never automatically resend.
- Preserve newer local typing against late loads, saves and send completions; simultaneous tabs must surface revision conflicts rather than silently overwrite one another.
- Authenticate all draft reads and writes; isolate identities, channels, threads and worlds; reject inaccessible/private targets without SQL changes. Fresh/reset worlds contain no drafts.
- Exercise source and local keyboard, focus, narrow layout and matched visual states. Scheduled and Sent remain pending separate capabilities.

Historical workflow receipt (superseded by current implementation above): no V2.drafts implementation or acceptance checks were added. The focused lifecycle regression rerun passed 4 tests with 10 existing deprecation warnings; an owned local browser/core smoke and source/local matched capture were not run. The capability was missing at that historical snapshot; the current implementation
and remaining acceptance gaps are recorded above. No visual comparison was claimed.

Source 2026-11-07: selecting `all-test` in New message, typing a synthetic message and navigating to Drafts & sent produced a second separate `#all-test` draft alongside the pre-existing channel draft. Edit allowed selection of the two synthetic rows and Delete presented a confirmation; confirming removed both, leaving the empty state. No message was sent. Restricted capture: `.local/chatter-ui/verticals/02-message-lifecycle/drafts-source-20261107/05-new-message-list.png`. That observation alone did not establish reopen/reload or DM/thread behavior; newer
independent source and local checks are linked in the current continuation above.

Reference draft observation: a plain synthetic draft in the Test workspace
reappeared after a settled reload and in Drafts & sent. The editor initially
appeared empty during loading, then hydrated the saved draft; merely waiting
for the editor to exist is not a persistence assertion. No message was sent.
Screenshot geometry must use measured actual capture dimensions: Ego returned
a host-sized 888×975 CSS-pixel capture at DPR 2 after a transient CDP override,
not the requested 1280×720/DPR 1. Existing images are observations, not a matched
visual acceptance pair.

## V1 closeout handoff

The closeout preserves this existing edit/delete implementation and its tests.
The complete repository run passed **594 tests** and the complete browser run
passed **107 tests**, including these message-lifecycle regressions. No fresh
source-fidelity review or full V2 acceptance is implied. Continue from this code;
do not discard or reimplement it merely because V2 remains unfinished. The
[current V1 receipt](01-acceptance.md#current-closeout) owns the final integrated
checks and source-evidence exception.

Historical verification: SQL-backed Playwright covers root/reply editing, cancellation, reload, other authors, deletion cancellation, retained threads/new replies, reply counts, rejected writes, committed lost responses and late navigation. The final frontend suite passed 97 tests in an isolated copy on separate ports with copied `node_modules`. An earlier run had one unrelated details-tab failure because two loading status elements were present; that test passed on rerun. The full Python suite passed 586 tests (17 existing deprecation warnings). Frontend typecheck, build and format, Chatter Ruff, mypy and ty, and `git diff --check` passed. Rich text, scheduling and forwarding remain outside this historical slice; their vertical ownership and any required behavior must be resolved rather than inferred from this receipt. The in-memory mutation overlay remains authoritative until reload, so updates made independently by another client are not live-synchronized.

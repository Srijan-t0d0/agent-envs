# Chatter refinement: implementation gates and agent brief

## Status and scope

Preparation is complete. Feature execution proceeds through the gates below;
preparation itself did not implement any of these features.
The approved sequence is **shell fidelity → older history → threads → reactions
(add/remove) → integration review**. Complete and verify one feature before
starting the next; retain the existing Vite/React/TypeScript/plain-CSS stack.

| Step | State | Completion gate |
| --- | --- | --- |
| P0: baseline and preparation | Complete | Frozen baseline, approved scope, acceptance cases, agent rules and separate baseline/preparation commits |
| F1: shell and message presentation | Complete — [report](f1/report.md) | 14 browser tests; Standards, Spec and independent visual gates passed |
| F2: older history | Not started | Cursor/scroll/race tests and independent SQL/SDK checks |
| F3: threads | Not started | SDK contract checks, durable replies, isolation and visual review |
| F4: reactions | Not started | Verified removal extension, add/remove UI and visual review |
| F5: integrated acceptance | Not started | Full regression suite, combined workflows, updated evidence and focused commits |

The current implementation supports channel navigation, the latest history page
and plain-text posting. The backend already supports reading/posting thread
replies and adding reactions; the UI does not yet expose them. Reaction removal
is an approved **future** extension, not a current endpoint. See
[PRODUCT.md](../../apps/chatter-web/PRODUCT.md) for product scope and
[SPEC.md](../../packages/chatter/SPEC.md#approved-next-increment-not-implemented)
for backend extension constraints.

## Frozen baseline and evidence

- Original backend base: `12ae755206b488016afe8bd0f83ec6b862016728`.
- Existing Chatter implementation committed separately as `42e8340`
  (`Add Postgres-backed Chatter web baseline`), after independent Standards/Spec
  acceptance found no blocking issues. New feature reviews start from this
  committed baseline and then each feature's own parent, not the old dirty tree.
- The pre-preparation snapshot contains bytes and SHA-256 fingerprints of 63
  scoped files, including previously untracked implementation files:
  `.local/chatter-ui/preparation-3xZeod/before-preparation.json` and
  `before-preparation/`. Hashes were rechecked before staging the baseline.
- Fresh backend verification:
  `.local/chatter-ui/implementation-checks/preparation-backend-au4XlltO/`.
  All nine commands passed, including **550 pytest tests**, the original
  assessment checks, both type checkers and the Docker build. The runner's initial
  mis-invocations remain in its logs; they are not counted as successful checks.
- Fresh frontend verification:
  `.local/chatter-ui/implementation-checks/preparation-frontend-20261106T054157Z-v20pcngy/`.
  Typecheck, formatting, build, **12 browser tests** and audit passed; audit found
  zero vulnerabilities. Configured listeners were absent before/after tests.
- [Existing evidence](comparison/manifest.json) covers general, engineering,
  draft, sent, reloaded and mobile states. All six published image hashes were
  checked during preparation. Existing pixels were not recaptured or newly
  visually reviewed in this step.
- Hover actions, older-history, thread and reaction states need new reference
  evidence. The existing mobile screenshot is local-only, not a matched narrow
  source reference. Capture the missing source states or report the affected
  visual gates as blocked; access/write approval is not assumed. Earlier
  screenshots do not establish their fidelity. Build hashes
  and package fingerprints are recorded in the fresh frontend logs; hashes
  alone do not establish which application state a screenshot depicts.

The private snapshot is a fallback for the formerly dirty/untracked baseline,
not a substitute for feature commits. Once the baseline is committed, pin each
feature's **actual parent commit** and use that as the review comparison point.
Historical comparison metadata describes the earlier dirty capture revision;
keep it historical rather than relabeling old captures as newly verified.
Preparation's independent Standards review passed after tightening the per-commit
safety rule; the independent Spec review found no blockers and identified the
source-state gaps recorded above. `check21.py` was rerun successfully after the
SPEC edit; local document links/anchors and unchanged runtime/test/config files
were checked separately. No feature implementation was started.

## Mandatory agent brief

The coordinator must include this section and the assigned feature acceptance
cases in **every** implementation/review dispatch. A skill name alone is not an
instruction to assume it has been loaded. Each agent reads the relevant sources
below and reports its allowed files and verification plan before editing.

1. **Ponytail full:** deliver the smallest complete change. Reuse existing
   modules, platform features and installed dependencies. Include affected
   callers/tests/fixtures; new non-trivial behavior gets a focused check.
2. **Codebase design:** use depth, interface, seam, adapter, leverage and locality
   when reasoning about architecture. Apply the deletion test. Hide real
   complexity behind a small interface; create a seam only where behavior
   actually varies. Exercise the same interface callers use.
3. **Architecture restraint:** follow the existing layers. Identify concrete
   friction before a refactor; keep unrelated refactoring separate. A shared
   abstraction must remove repeated complexity, not merely move it. No automatic
   whole-repo architecture report or design-it-twice ceremony for small changes.
4. **React discipline:** apply relevant upstream Vercel rules to this Vite app:
   independent requests in parallel, state derived during render where possible,
   interaction logic in handlers, correct effect cleanup and functional updates.
   Measure expensive paths before memoization. Next.js-only rules do not justify
   a framework migration, new data library or server-component machinery.
5. **Compatibility/security:** preserve the original six method contracts and
   check their regressions. Keep Postgres authoritative, timestamps/cursors as
   strings, and credentials server-side. Preserve private-channel isolation,
   request validation and cleanup. Keep the shared port config authoritative.
6. **Mutation safety:** distinguish rejection from an uncertain committed write.
   No automatic write retries or fake optimistic success. Preserve drafts on
   uncertainty; verify persistence and unrelated state independently.
7. **Visual authenticity/accessibility:** use measured original states and
   independently authored React/CSS/icons. Inspect source markup/styles/network
   only as evidence; source executable JS/CSS/assets are not our implementation.
   Preserve keyboard access, semantic labels, focus and usable narrow layouts.
8. **Evidence/privacy:** inspect only the approved synthetic workspace. Keep
   original/derivative captures local until privacy/reuse review permits sharing.
   Coordinate browser ownership. New source writes require approval of their
   exact action/text; existing reference content may be inspected read-only.
9. **Working tree/Git:** touch only assigned files; preserve unrelated edits.
   Agents never stage, commit, reset, amend or push. Before **every** commit,
   including preparation, the coordinator stages explicit paths/hunks, inspects
   the complete staged diff/status and confirms only the intended verified step
   is included. If unrelated work is already staged, leave it intact and resolve
   that conflict before committing. No blanket staging or history rewriting.
10. **Honesty:** return changed files, commands/exit codes, evidence paths,
    remaining limits and any blocked gate. Report failures; do not silently fix
    unrelated code, truncate coverage or claim unrun checks.

### Principle sources

- [Ponytail](https://github.com/dietrichgebert/ponytail): use the installed
  `ponytail/SKILL.md`, full level, and the brief above.
- [Vercel React best practices](https://github.com/vercel-labs/agent-skills/blob/1a2c79d4e6c4a2283dc2c614b6538cbe1ed5ca62/skills/react-best-practices/SKILL.md):
  read the applicable linked rules. The installed summary is older than this
  pinned source; it is not the exhaustive current rule list.
- [Codebase design](https://github.com/mattpocock/skills/blob/4ae2317ddb22b046e26455e4f9c9b3aaaf62212d/skills/engineering/codebase-design/SKILL.md):
  full source resolved during preparation; no global installation was performed.
  Read its deepening/design-alternatives references only when that decision arises.
- [Improve codebase architecture](https://github.com/mattpocock/skills/blob/4ae2317ddb22b046e26455e4f9c9b3aaaf62212d/skills/engineering/improve-codebase-architecture/SKILL.md):
  apply its locality/depth principles; the full audit is a separate task.
- [Code review](https://github.com/mattpocock/skills/blob/4ae2317ddb22b046e26455e4f9c9b3aaaf62212d/skills/engineering/code-review/SKILL.md):
  independent **Standards** and **Spec** reviewers, with fresh contexts and a
  validated comparison point. Keep the two verdicts separate; smells are
  judgment calls, not automatic violations. Use this plan and PRODUCT/SPEC as
  the spec source; no issue-tracker setup is needed for this bounded task.

These are pinned principle sources, not permission to add their example
libraries. Project requirements, current source and measured evidence win over
inapplicable examples.

## Roles, models and ownership

| Role | Planned model | Permission and responsibility |
| --- | --- | --- |
| Coordinator | `gpt-6.1-sol` | Own acceptance, integration, status and commits |
| Bounded file/symbol discovery | `gpt-6-luna` (`Explore`) | Read-only; locate paths/callers, no final correctness verdict |
| Reference/contract research | `gpt-6.1-terra` | Read-only evidence, citations and unresolved decisions |
| Backend/frontend implementation | `gpt-6.1-terra` | One scoped writer per lane; focused tests with code |
| SDK/DB, Standards, Spec and visual review | `gpt-6.1-sol` | Independent fresh contexts; no repair edits |

These are planned explicit selections, not claims that every model is always
available. Verify availability before dispatch; report any fallback rather than
silently changing models. The preparation checks used the general-purpose agent
default (`gpt-6.1-terra`); baseline acceptance uses `gpt-6.1-sol` independently.

- Pipeline each feature: reference/contract → implementation → independent
  verification → repairs → re-verification → coordinator acceptance/commit.
- Research lanes can overlap. Frontend may proceed once its contract is stable;
  final browser acceptance waits for backend verification. Features remain
  sequential. Skip backend implementation dispatches when existing behavior fits.
- Prefer read-only concurrency and one writer per file. Shared CSS, `App.tsx`,
  response parsing and backend registry edits have explicit owners. Use isolated
  worktrees only after the baseline commit and only for conflicting writers;
  uncommitted work does not automatically appear in another worktree.
- Reference capture and local review use coordinated browser sessions; separate
  agents must not navigate a shared tab concurrently. Privacy approval applies
  before source evidence is handed to another agent or external service.
- Each handoff states: feature ID, parent commit, allowed files, current contract,
  evidence paths, commands/exit codes, blockers and residual risks. Reviewers
  derive expectations from the spec/reference, not just implementation tests.
- Before each feature commit, require separate fresh-context Standards and Spec
  verdicts plus applicable SDK/DB/browser/visual gates. Each reviewer decides its
  own criteria, not whether a concurrently running review has finished. The
  coordinator combines all verdicts afterward; a visual pass cannot override a
  functional or permission failure.
- Run executable gates, not opinion-only approvals. Resume the responsible writer
  for targeted repairs. After two unsuccessful repair rounds, report the blocker
  and ask for a decision; do not loop silently or advance the feature.
- Run one feature workflow at a time, with structured handoffs and executable
  gates. It returns `ready_for_commit` only after independent checks; it never
  stages or commits. The coordinator inspects actual changes before committing.
- Use the status table above as the single feature tracker. Update it after each
  accepted step; no workflow-management application is being introduced.

## Ordered feature acceptance

### F1 — Shell, message rows and hover actions

Scope: sidebar/header alignment, typography, message grouping/spacing, composer
states, authored icons and accessible hover/focus actions. Keep unsupported
controls visibly unavailable; later feature actions remain unavailable until
connected. Avoid simulating source onboarding/art as backend messages.

- Capture/review channel, selected row, hovered/focused message, empty/filled
  composer and narrow states at the existing capture conditions.
- Record intended measurements and remaining licensed-asset substitutions.
- Existing navigation/send/error/privacy tests pass; no backend behavior change.
- Independent reviewer compares original and clone at matching state/viewport,
  separating fixture/asset differences from geometry and interaction defects.

### F2 — Older history

Reuse `conversations.history` and its opaque cursor. Extend the frontend's wire
parsing to retain pagination rather than introducing another backend route.

- Load at least three pages; display chronological top-level messages without
  duplicates or missing items. The next cursor, not page length, ends paging.
- Prepending preserves the visible message anchor/scroll offset. Channel changes
  cancel or isolate late pages. Errors leave existing messages and a retry path.
- Verify behavior when a new message arrives between page requests, and verify
  the resulting message IDs/timestamps against SDK responses and SQL.
- Reference evidence includes the older-message affordance and scrolled state;
  use the smallest supported affordance if the original behavior differs.

### F3 — Thread panel

Reuse `conversations.replies`, `chat.postMessage(thread_ts=...)` and derived
parent counts. Expected source areas: frontend response parsing, selected channel
presentation, a thread-lifetime module only if needed, and browser tests. Backend
changes require a demonstrated gap, not a duplicate thread implementation.

- Parent first, replies ascending, cursor paging, reply count and reply-to-reply
  resolution agree with SDK/SQL. Ordinary replies stay out of channel history.
- Opening/changing/closing threads manages focus; drafts and pending work are
  keyed by channel + parent. Late reads/writes cannot overwrite another thread.
- One action saves one reply; reload retains it. Rejection preserves the draft;
  lost-response uncertainty never automatically resends.
- Reference states: open empty/populated thread, focused draft, confirmed reply,
  loading/error and narrow layout. Browser failures may be injected locally,
  clearly distinguished from observed source error states.

### F4 — Reactions and removal

First implement/verify the bounded extension defined in SPEC; then connect the
UI. Reuse the world's emoji registry. Expose only its public names through the
existing authenticated bootstrap if needed; do not hardcode a second authority
or add a speculative emoji provider/library.

- Unchanged `WebClient` over real HTTP performs add/read/remove/read on both
  channel messages and replies. Counts equal users; only the caller's row is
  removed. Unrelated messages/users/reactions remain unchanged.
- Duplicate add, absent/foreign-owner removal, invalid target/name, permission
  and concurrent operations have spec-consistent outcomes and no partial writes.
- A finite picker, counts, current-user selection, pending/failed states and
  keyboard dismissal work without hover-only access or automatic write retries.
- New source states: picker, unselected/selected reaction and changed count;
  local tests add persisted-after-reload and error/uncertain-outcome evidence.
- Prefer separate focused commits for the verified backend extension and the
  verified frontend interaction if they are independently complete.

### F5 — Combined acceptance and handoff

- Switch channels while history/thread reads are pending; react to a reply;
  load older history; reload after writes; reset the owned world.
- Verify private-channel isolation, unchanged original six-method SDK behavior,
  credential/file protections, launcher cleanup and narrow/keyboard layouts.
- Run the frontend script checks/audit and all nine backend commands recorded in
  the existing comparison report. Update reviewed screenshots, state metadata,
  runtime licenses and implementation fingerprints for the final tree.
- Standards and Spec reviewers independently report required issues with evidence;
  a separate visual verdict names residual fidelity gaps. Required issues are
  fixed and rechecked before acceptance.
- Coordinator follows the mandatory per-commit policy above and records the
  accepted step's hash/results. No push or unrelated-file cleanup.

## Deferred work

Search, DMs, uploads, message edits/deletes, rich text, realtime transport,
production authentication, generated frontend wire types and redistribution of
restricted Slack material remain deferred. Do not turn this increment into a
framework migration, schema-generation project or general-purpose state layer.

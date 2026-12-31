# F3 — Durable thread conversations

Historical feature evidence; acceptance here is not vertical completion under the current [completion policy](../README.md#vertical-completion-policy).

## Result

The message action and reply-count control open a real thread panel using the
existing `conversations.replies` and `chat.postMessage(thread_ts=...)` methods.
The parent precedes ascending replies; cursor pages are deduplicated and repeated
cursors fail with an explicit read retry. Replies never enter channel history.

Drafts, pending-write guards and confirmed replies are scoped by channel and
parent. Closing, switching threads or navigating channels does not redirect a
late response or erase another draft. Successful replies remain visible if a
subsequent read fails. Rejected or unconfirmed sends retain the draft and never
retry automatically. Uncertain replies now explicitly direct the user to reopen
the thread and inspect its replies, not the channel timeline.

The desktop panel follows the observed source layout below the shared header and
tabs, with its composer following thread content. Narrow desktop emulation uses
a contained overlay with working pointer close/reopen and keyboard focus/Escape.
Other unsupported actions remain disabled. No backend, dependency, port or
browser-persistence changes were made.

## Source performed before implementation

The approved synthetic source exercise posted a parent and reply, reloaded and
reopened the actual Slack thread, and verified one persisted reply and editor
focus. Source captures 08–15 and `thread-measurements.json` remain ignored in
`.local/chatter-ui/real-slack-exercise-1793949771946/`.

At the source desktop baseline, the panel measured 367×587 CSS pixels and its
editable area 332×38. These measurements and the inspected source images guided
the implementation; no extracted source assets or executable code are shipped.

## Verification

- **31/31 browser tests passed** after the final layout repair, including the
  existing channel/history/security regressions and ten thread cases.
- Owned-world DOM, SQL and real SDK replies agree on parent/reply timestamps,
  ordering, cursor pages, reply counts and reply-to-reply parent resolution.
  A newly posted channel parent also receives a correct durable reply count.
- Tests cover one in-flight reply, reload/reopen persistence, scoped drafts,
  rejected and committed-but-unconfirmed writes, late reads and successful late
  acknowledgments, read-refresh failure after confirmation, repeated cursors,
  narrow pointer operation and keyboard focus.
- Typecheck, formatting, production build, audit and both helper Ruff checks
  passed. Audit found zero vulnerabilities. Configured listeners were absent
  before and after verification.
- After the review's recovery-text repair, the targeted channel and thread
  uncertain-response tests, typecheck, formatting and build passed again.
  This copy-only repair did not invalidate the prior full-suite result.
- The unchanged backend retains its earlier 550-test baseline; that full suite
  was not rerun for this frontend-only feature.

Full receipts: `.local/chatter-ui/f3-implementation-T5vYK9wd/`, especially
`browser-final.log` and `results-final.log`. The enclosing shell's final exit one
came from `lsof` finding no listeners, not a failed check. Recovery-text receipts:
`.local/chatter-ui/f3-recovery.gGdHgc/`.

## Independent review

Standards passed. Spec review identified misleading channel-history recovery
advice for an uncertain reply. The coordinator corrected it and added positive
thread-guidance and negative channel-guidance assertions to the existing
lost-response test. The independent reviewer confirmed the repair and issued
final **Standards: Pass / Spec: Pass** verdicts after inspecting both targeted
passing tests and the check receipts.

The requested review model was Sol; the platform fell back to Terra. The reviewer
had a fresh context and was separate from the implementer; the fallback is not
represented as a Sol review.

## Images and limitations

Inspected synthetic local states: [`desktop`](states/desktop.png) and
[`narrow`](states/narrow.png). [`manifest.json`](manifest.json) fingerprints these
images and the implementation files. The narrow view is desktop emulation, not
proof on a real phone or matched narrow-source thread capture.

Thread times are absolute rather than the source's relative labels. Fixture
users/messages/dates, initials instead of source avatars, authored icons and
licensed Lato remain disclosed differences. This is not a pixel-identity claim.
Reaction controls remain a separate, unimplemented UI step.

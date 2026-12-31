# F2 — Older history

Historical feature evidence; acceptance here is not vertical completion under the current [completion policy](../README.md#vertical-completion-policy).

## Result

Older messages load automatically on upward scroll through the existing
`conversations.history` cursor. The latest page still opens at the bottom.
Prepending preserves the current visible message, deduplicates timestamps and
keeps chronological order. Initially empty or short pages fill automatically
until scrolling is possible, the cursor ends or a read fails. Failures retain an
explicit retry; writes are never retried automatically.

Thread and reaction UI implementation remains separate. No backend methods,
ports, dependencies or persistence authority changed.

## Real Slack exercise before alignment

The source exercise sent and individually verified 50 uniquely labeled synthetic
messages in the approved workspace. After reload, recent markers 028–050 were
rendered; scrolling upward exposed markers 001–007 and the channel beginning.
There was no manual older-history button. The initial manual-button draft was
held uncommitted and reworked **after** this actual source exercise.

This establishes the user-facing scrolling interaction. It does **not** establish
whether Slack requested another network page or exposed already-cached data.
The source and local message counts, users, timestamps and avatar assets differ;
this is not a matched-pixel or complete Slack implementation claim.

The same source session subsequently exercised a persisted thread reply and
reaction add/remove for the later features. It left 52 synthetic posts in place;
no source messages were deleted. Source images, measurements and raw diagnostics
remain ignored under `.local/chatter-ui/real-slack-exercise-1793949771946/`.
No restricted source pixels or executable assets are published here.

## Verification

- **21/21 real-Postgres browser tests passed** after the final production repair.
- Three history pages agree across the DOM, independent SQL and real Slack SDK
  responses against the **same owned fixture world**, including a new post
  between requests. A complete before/after SQL snapshot verifies reads did not
  mutate state.
- Tests cover the visible anchor after scrolling while a request is held,
  read failure/retry, new-post cursor stability, late older responses after
  navigation, initially empty/short pages, intermediate empty pages and repeated
  cursor rejection. Blank API errors become a nonempty fallback and cannot
  trigger an automatic underfill retry loop. Held-route completion precedes
  stale-response assertions.
- Typecheck, formatting and production build passed on the final repair.
  Audit reported zero vulnerabilities and helper Ruff checks passed before that
  repair; dependencies and Python helpers did not subsequently change.
- The existing SDK iterator integration test passed before alignment. The final
  browser tests additionally execute the real SDK against their own fixture.
- The unchanged backend retains its previously verified 550-test baseline;
  the full backend suite was **not** rerun for these frontend changes.

Final logs: `.local/chatter-ui/f2-final.SmlFtD/` (targeted blank-error test,
full 21-test suite, typecheck, formatting and build). Earlier aligned checks,
audit, Ruff and underfill receipts are in
`.local/chatter-ui/f2-aligned-20260719-01/`. The directory label is not evidence
of the source browser's calendar clock.

## Independent review

Standards and Spec review accepted the source-aligned interaction, isolation and
same-world SDK/SQL evidence, but correctly blocked the first aligned draft:
underfilled pages could strand keyboard/touch users. The repair adds automatic
underfill loading, suppresses premature empty-channel text and adds two
no-gesture regressions. Follow-up review also caught the blank-error retry-loop
case; the API boundary now supplies a nonempty error fallback, with an explicit
retry regression. Final independent **Standards — pass** and **Spec — pass**
verdicts found no remaining blocker; the reviewer inspected the final 21-test
receipt without unnecessarily rerunning it.

## Local image and remaining limits

[`states/older-loading.png`](states/older-loading.png) is an inspected synthetic
local 1280×720 loading state, not a source comparison. Its bytes and the
implementation files are fingerprinted in [`manifest.json`](manifest.json).
Licensed Lato, authored icons and initials remain deliberate substitutions.
Source loading-animation details, source network pagination, multi-author source
grouping, real mobile behavior and unimplemented thread/reaction UI are not
claimed verified by F2.

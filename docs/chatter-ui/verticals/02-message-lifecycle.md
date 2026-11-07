# Vertical 2 — message lifecycle

**Status: unfinished.** The implementation and historical checks below cover a text-only slice, not full vertical acceptance. Required source fidelity and public API behavior, including the documented unsupported/unverified behavior, must be verified and gaps resolved under the [vertical completion policy](../README.md#vertical-completion-policy). The source observations below remain historical; the V1 closeout regression run is not V2 acceptance.

The frontend now provides plain-text edit and delete controls for the signed-in author's live messages in writable channel and thread views. Edit is inline, prefilled, cancellable with Escape, and marks edited messages. Delete asks for confirmation and explains retained replies. Rejected writes remain editable; an uncertain outcome locks that message until a read-only reload, without retrying the write. Confirmed changes are overlaid by channel and timestamp at the App boundary so channel history, confirmed composer posts and thread reads cannot resurrect deleted text. Thread reads refresh after mutation without resetting drafts or channel pagination.

Deleted roots with replies retain the sanitized placeholder and thread, including new replies; roots without replies disappear. Deleting a reply updates the displayed count. These display semantics are Chatter-specific and do not imply a Slack public API contract. The backend text-only `chat.update` and `chat.delete` contract is documented in `packages/chatter/SPEC.md`.

Source observation in taskSpace 19: the synthetic deleted parent remained visible as “This message was deleted.” with its replies, and a subsequent synthetic reply appeared in the thread. The source menu and inline prefilled editor were revisited; Escape canceled editing. Source menu/edit captures (`/tmp/chatter-source-lifecycle-menu.png`, `/tmp/chatter-source-lifecycle-edit.png`) and local thread menu/edit captures (`/tmp/chatter-local-thread-menu.png`, `/tmp/chatter-local-thread-edit-final.png`) were visually inspected with local fonts loaded. The local menu intentionally contains only the supported actions, and the plain-text editor lacks the source's rich formatting toolbar; the narrow split-thread layout also differs from source. Screenshots are temporary evidence, not acceptance.

## V1 closeout handoff

The closeout preserves this existing edit/delete implementation and its tests.
The complete repository run passed **594 tests** and the complete browser run
passed **107 tests**, including these message-lifecycle regressions. No fresh
source-fidelity review or full V2 acceptance is implied. Continue from this code;
do not discard or reimplement it merely because V2 remains unfinished. The
[current V1 receipt](01-acceptance.md#current-closeout) owns the final integrated
checks and source-evidence exception.

Historical verification: SQL-backed Playwright covers root/reply editing, cancellation, reload, other authors, deletion cancellation, retained threads/new replies, reply counts, rejected writes, committed lost responses and late navigation. The final frontend suite passed 97 tests in an isolated copy on separate ports with copied `node_modules`. An earlier run had one unrelated details-tab failure because two loading status elements were present; that test passed on rerun. The full Python suite passed 586 tests (17 existing deprecation warnings). Frontend typecheck, build and format, Chatter Ruff, mypy and ty, and `git diff --check` passed. Rich text, scheduling and forwarding remain outside this historical slice; their vertical ownership and any required behavior must be resolved rather than inferred from this receipt. The in-memory mutation overlay remains authoritative until reload, so updates made independently by another client are not live-synchronized.

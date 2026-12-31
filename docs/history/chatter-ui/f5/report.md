# F5 — Integrated acceptance

Historical feature evidence; acceptance here is not vertical completion under the current [completion policy](../README.md#vertical-completion-policy).

## Accepted scope

Shell/message focus, older-history scrolling, durable thread conversations and
parent/reply reaction add/remove are accepted over the real PostgreSQL world.
The original six Slack-shaped methods remain compatible; the only added Slack
method is the bounded `reactions.remove`. The existing authenticated display
bootstrap now also exposes sorted world-registry emoji names.

Feature commits and detailed evidence:

| Step | Commit | Evidence |
| --- | --- | --- |
| Shell/focus | `35b627c` | [F1](../f1/report.md) |
| Older history | `f7b36a4` | [F2](../f2/report.md) |
| Threads | `94651e9` | [F3](../f3/report.md) |
| Reactions | `99673da` | [F4](../f4/report.md) |

The combined browser case loads older messages, opens an older parent, posts a
reply, reacts to that reply, reloads, loads the parent again and verifies the
persisted reply/reaction. Owned-world SQL and real SDK checks accompany the
feature cases; they are not live-Slack tests.

## Final verification

- **41/41 browser tests passed** after a final picker-label repair. Each picker
  now uses React `useId`, so keyboard-opening another instance cannot produce
  duplicate search IDs or misassociated labels. The focused regression,
  typecheck, formatting and production build also passed.
- **565 backend tests**, the three assessment checks, Ruff/format, Docker and
  final mypy/ty checks passed during F4. Fifteen focused backend tests passed
  after the documented type-only repairs. Backend bytes did not change in F5;
  the full suite was not redundantly rerun.
- Audit found **zero vulnerabilities**; dependencies did not change afterward.
  Six known SQLModel DML deprecation warnings remain.
- The independent reviewer accepted Standards, Spec and integration, then
  confirmed the bounded label repair against the final 41-test receipt. Sol was
  requested but unavailable; the actual independent reviewer used
  `openai/gpt-6.1-terra`.
- Coordinator checks verified historical/current implementation and image
  fingerprints, built license/notice copies, all bundled fonts against the
  licensed Lato package, absence of credential/source-runtime markers in built
  text assets, local documentation links/anchors and restricted-source exclusion.

Final frontend receipts: `.local/chatter-ui/f5-final.5BCXmx/`. The fail-fast runner
completed successfully; individual logs contain command output rather than
separate exit annotations. F4's per-command exit receipts remain in
`.local/chatter-ui/f4-implementation-20260625/`. Artifact checks are recorded in
`.local/chatter-ui/final-artifacts.0LlC3a/` and the final closeout receipts.
[`manifest.json`](manifest.json) fingerprints the final implementation and reuses
the already inspected, visually unchanged F4 captures.

## Source-first and fidelity boundaries

Agents actually sent and reloaded 50 source messages, scrolled to older content,
posted/reopened a persisted thread reply, and added/removed eyes on both the
source parent and reply with reload checks. The first manual-history draft was
held and aligned after that source exercise; threads/reactions were implemented
after their source workflows. These 52 fixture posts remain in the approved
workspace. No source posts were deleted and no bot or credentials were installed.
The source browser task space was handed back to the user with both existing
pages preserved.

Restricted source captures and comparisons remain ignored and unpublished.
Native Unicode emoji, initials, authored icons/styles and licensed Lato are
intentional substitutions; the finite picker is not Slack's full catalog. Thread
times are absolute. Source multi-author reactions and network paging versus
cached rendering remain unmeasured. Narrow screenshots demonstrate desktop
emulation usability, not real-mobile or pixel-identical source fidelity.

Search, DMs, files, settings, editing/deletion, realtime delivery, rich text,
production login and generated frontend wire types remain deferred. Start/reset
instructions are in the [frontend README](../../../../apps/chatter-web/README.md).

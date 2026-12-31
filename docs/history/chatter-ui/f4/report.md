# F4 — Reactions on messages and replies

Historical feature evidence; acceptance here is not vertical completion under the current [completion policy](../README.md#vertical-completion-policy).

## Result

Channel messages and thread parents/replies share reaction chips, current-user
selection and a searchable picker backed by the same world's emoji registry.
Actions use the existing addition method and the bounded `reactions.remove`
extension; a successful command is followed by a server read before displayed
counts change. Pending guards are shared by target. Unconfirmed writes and failed
confirmation reads offer read-only recovery, never automatic write retries.

Reaction-specific read epochs prevent a held stale read from undoing a confirmed
change. Later fresh reads can update the same target in both channel and thread
views. Thread reply-count overlays no longer overwrite reaction metadata.
Keyboard opening, search, selection, Escape/focus return and narrow placement
are covered; other unsupported actions remain disabled.

## Backend scope

The seventh method uses the existing authentication/body/dispatch conventions.
Removal validates the specified message-only target and deletes only the caller's
exact reaction with an atomic `DELETE … RETURNING`. Concurrent same-row removals
yield one success and one `no_reaction`. Other users, targets, remaining row IDs
and unrelated state are preserved. Members may remove their own reactions from
archived channels: an explicit clone policy, not measured live-Slack behavior.

Authenticated bootstrap adds sorted public `emoji_names`; user display fields
and HTTP-401 auth behavior remain intact. No schema, dependency, port, world clock
or browser-persistence changes were made. The original six methods remain the
compatibility baseline; full details are in [SPEC](../../../../packages/chatter/SPEC.md#implemented-refinement-extensions).

## Real Slack performed first

Before implementation, the source agent added eyes through the actual picker,
verified selected count one after reload, clicked the chip to remove it and
verified absence after another reload. This was done on both the synthetic
channel parent and its thread reply, preserving the other target.

The source picker measured 361×468 CSS pixels; the reply probe placed it at
(904,15). The chip measured 43×24 and increased the reply row from 52 to 84 pixels.
A briefly cached chip during post-removal reload disappeared without another
action; this is a loading observation, not a second mutation.

Source captures 11–18 remain ignored in
`.local/chatter-ui/real-slack-exercise-1793949771946/`. No source pixels, executable
bundles, CSS assets, credentials or unrelated account content are published.

## Executable evidence

Evidence directory: `.local/chatter-ui/f4-implementation-20260625/`. Its label is
not a claim about the source browser's calendar clock. Every final command log
records its exit code; retained failed attempts are not counted as passes.

- **40 browser tests passed** in `freshness-frontend-browser.log`, including the
  original regressions and nine reaction cases. The combined case loads older
  history, posts a reply, reacts and reloads against a real owned Postgres world.
- Same-world SDK/SQL/DOM comparisons cover parent and reply groups, current-user
  selection/counts, last-group disappearance and unrelated-state preservation.
  Other cases cover shared pending guards, rejected and committed-but-unconfirmed
  writes, stale held reads, late acknowledgments, keyboard and narrow placement.
- Final frontend typecheck, formatting, build, audit and helper Ruff checks
  passed (`freshness-*` logs); audit found **zero vulnerabilities**.
- Root assessment checks **22c, 22b and 21**, full pytest (**565 passed**), Ruff,
  format check and Docker build passed (`backend-*` logs).
- Initial mypy/ty failures were corrected with type-only repairs. Both final
  type checkers and **15 focused backend tests** passed (`repair-*` logs).
  The full pytest run preceded those type-only repairs; it was not falsely
  represented as a second full run afterward.
- Pytest retains six known SQLModel DML deprecation warnings. Configured
  listeners were absent before and after tests; no unrelated service was stopped.
- Captures were inspected with fonts loaded, DPR 1 and en-US; their executable
  capture checks are in `capture-verification.log`.

## Independent review

A fresh independent reviewer accepted **Standards**, **Spec** and the integrated
workflow after inspecting the actual code, source/local images and command
receipts. No blocking issue remained. Full suites were not redundantly rerun
for read-only review. Sol was requested but unavailable; the actual reviewer
model was `openai/gpt-6.1-terra`, disclosed rather than presented as a Sol review.

## Local images and limits

Inspected synthetic images: [`desktop reply`](states/desktop-reply.png) and
[`narrow picker`](states/narrow-picker.png). Their bytes and implementation files
are fingerprinted in [`manifest.json`](manifest.json).

The picker deliberately contains only world-registry names, not Slack's full
catalog/categories. Native Unicode glyphs, authored styling/icons, initials and
licensed Lato are substitutions. Chip/popup geometry is recognizable, not
pixel-identical. Multi-user counts are verified in the clone, not measured on
multiple real-Slack authors. Source network paging versus caching remains
unknown. Thread times remain absolute; narrow screenshots are desktop emulation,
not real-phone or matched narrow-source fidelity claims.

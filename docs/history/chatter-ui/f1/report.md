# F1: message actions and shell fidelity

Historical feature evidence; acceptance here is not vertical completion under the current [completion policy](../README.md#vertical-completion-policy).

**Accepted against parent `5f6db22`.** The original and local desktop shell,
message typography and composer geometry already matched the measured baseline;
F1 preserves those properties instead of rewriting them. This increment adds
pointer/keyboard message-action presentation and a usable narrow adaptation.
Backend methods, response parsing, credentials, shared ports and dependencies
are unchanged. Actions remain unavailable until their later features connect.

## Change and evidence

- Hovering or keyboard-focusing a message reveals five independently authored,
  native-disabled actions: reaction, thread reply, forward, to-do and more.
  Labels explicitly say they are unavailable. Full-article keyboard focus has a
  visible outline; this is an accessibility substitution for source timestamp
  focus, not a claim that disabled buttons are keyboard-interactive.
- Desktop controls use the observed 32px rhythm in a 40px-high toolbar. Omission
  of the source's three quick reactions makes the local toolbar 168px rather
  than 264px wide. Icons are authored locally; no Slack runtime/assets are shipped.
- At widths up to 900px, actions are in flow below the message text rather than
  overlapping metadata. The independent narrow review measured 4px clearance
  below text and no intersection with author, timestamp or message content.
- The desktop header remains `(360,41) 915×49`; composer `(380,573) 875×118`;
  editor `873×38`; message text starts at x420 with 15px/22px typography.
  These are preserved baseline measurements, not newly achieved improvements.
- Local narrow layout intentionally remains usable rather than reproducing the
  source's clipped 390px desktop-emulated layout. It is not pixel-equivalent.

Public local-only evidence:

- [Desktop hover](states/general-hover.png)
- [Narrow keyboard focus](states/narrow-focus.png)
- [Content fingerprints and capture dimensions](manifest.json)

The complete independently inspected local state pack is retained in ignored
`.local/chatter-ui/f1-visual-rereview-20261106/`: general/engineering, desktop
hover/focus, empty/filled composer, narrow empty/focus/hover, measurement JSON
and the detailed review. New read-only source observations are retained in
`.local/chatter-ui/f1-reference-20261106-readonly/`; the original filled-composer
reference remains historical. Source material and source/local derivatives are
not included here and have no implied redistribution clearance.

## Verification and failures

Final executable verification in
`.local/chatter-ui/f1-verification.ODDEtn/` passed typecheck, format check, build,
**14 browser tests** (all original 12 plus two focused fidelity tests) and audit
(**zero vulnerabilities**). New tests exercise pointer reveal, real Tab focus,
disabled labels, viewport containment, author/time/text non-overlap and usable
narrow composer entry. Final independent Standards, Spec and visual verdicts all
passed. The coordinator inspected the actual diff, both public images and
verification/review receipts before acceptance.

Retained failures were resolved rather than suppressed:

1. The first new keyboard test started from the wrong sidebar link; it was fixed
   to exercise actual Tab navigation and rerun.
2. Independent visual review found the initial narrow toolbar obscured the author
   and timestamp. A regression assertion reproduced it; in-flow placement fixed
   it and passed fresh visual review.
3. Standards/Spec reviewers initially treated the concurrent visual verdict as a
   pending blocker despite finding no issue in their own dimensions. This caused
   redundant verification rounds. Future dimension reviews decide their own
   criteria; the coordinator combines all required verdicts after they finish.

Owned manual/test processes were stopped; unrelated services were untouched.
Backend suites were not rerun for this frontend-only change; their preparation
baseline remains 550 passing tests with all nine backend checks successful.

## Remaining differences

Seeded users/messages/timestamps, initials avatars, licensed Lato, authored icons,
omitted onboarding/Slackbot artwork and unavailable features remain material
source differences. Narrow evidence is desktop emulation, not a real mobile
browser. No new live source draft was entered or sent. This is scoped F1
acceptance, not full Slack parity, production authentication or source-rights
clearance. Older history, threads and working reactions are subsequent steps.

# Chatter UI reconstruction

Chatter recreates a bounded Slack workflow over a deterministic Postgres world. The browser interface and HTTP API must read and write the same application state.

## Evidence layout

- [`f5/report.md`](f5/report.md): completed integrated acceptance, final 41 browser tests, backend verification reuse, artifact checks and handoff boundaries.

- [`f4/report.md`](f4/report.md): source-exercised parent/reply reactions, bounded removal, integrated workflow acceptance, 40 browser tests and 565 backend tests.
- [`f3/report.md`](f3/report.md): durable source-exercised thread conversations, same-world SQL/SDK checks, desktop/narrow captures and 31 passing browser tests.
- [`f2/report.md`](f2/report.md): source-exercised older-history scrolling, underfill/error repairs, same-world DOM/SQL/SDK checks and 21 passing browser tests.
- [`f1/report.md`](f1/report.md): accepted hover/keyboard message actions, narrow-layout repair, reviewed local screenshots and 14 passing browser tests. The historical baseline below remains unchanged.
- [`implementation-plan.md`](implementation-plan.md): approved next increment, ordered acceptance gates, mandatory agent principles, model assignments and focused-commit policy. Preparation and F1–F5 are complete and accepted.
- [`comparison/report.md`](comparison/report.md): implementation results, measured visual matches/gaps, 12 browser tests, 550 backend tests and exact final verification commands.
- [`comparison/states/`](comparison/states/): reviewed local screenshots and measurements for all five workflow states, plus a narrow supplemental check.
- [`../../apps/chatter-web/README.md`](../../apps/chatter-web/README.md): frontend install/start/stop/reset instructions and bootstrap contract.
- `reference/`: reserved for source material cleared for redistribution; no source pack is published here yet.
- `../../.local/chatter-ui/`: ignored scratch space for source captures, source/local difference images, raw test logs and sensitive diagnostics. Never stage its contents.

All five reference states and the implementation have been captured and compared locally. Source PNGs, sanitized DOM, styles, state notes and manifest passed the capture-pack checks, but Slack asset redistribution rights are unresolved. The source pack and its derivative difference PNGs therefore remain ignored, with exact relative paths in the comparison report. Public local screenshots are not a substitute for a shareable source pack or a claim of pixel identity. Add source artifacts only after privacy and reuse review; Git tracking does not imply permission to redistribute third-party material.

## First workflow

1. View a channel's sidebar, timeline and empty composer.
2. Switch to another channel and back.
3. Enter an approved synthetic message.
4. Send it once.
5. Reload the same channel and confirm the message persists.

Use five reference states: `general`, `engineering`, `draft`, `sent` and `reloaded`. Record viewport, browser, theme, data mapping, selected channel and scroll/focus state. The capture contract uses a 1280 × 720 CSS-pixel viewport at device scale factor 1 and 100% zoom.

## Reconstruction approach

Capture the relevant structure and measurements, implement real React components, connect them to the existing API and iterate on visual differences. Do not substitute an unrelated chat product, render source screenshots as the interface or assume a downloaded production bundle is compatible with Chatter.

Use `conversations.list`, `conversations.history` and `chat.postMessage` for the first workflow. Postgres remains authoritative. Browser-only state is not a substitute for persisted messages. Older history loads on upward scroll through the existing history cursor. Thread conversations now use the existing replies/posting methods. Parent/reply reaction controls use the existing addition and verified bounded removal methods; see the implementation plan. Search, DMs, files and settings remain outside this increment.

## Independent verification

Visual evidence matches viewport, theme and interaction state, while explicitly documenting the source-workspace versus Chatter-seed data differences. Functional evidence checks channel isolation, sending, error handling and persistence through reload, with independent database assertions. The report lists the large omitted-onboarding/asset gaps separately from exact header/composer geometry matches; an image score is not application completeness.

The comparison report should identify the code revision or dirty-tree state, commands run, results, source/clone artifact paths and known limitations. Keep private paths, credentials and personal data out of shareable reports.

## Privacy and reuse

Use only an approved synthetic workspace. Obtain approval for the exact source channel and message before posting. Never capture credentials, browser storage, authorization headers or unrelated private content.

Raw and unreviewed captures belong under `.local/chatter-ui/`, outside the public evidence directories. Promote only reviewed, shareable files into `reference/` and `comparison/`. If redistribution rights for an image, font, CSS or other material are unresolved, keep it out of those directories and document a substitute or limitation. Do not embed proprietary executable bundles.

## Primary references

- [Microsoft Research: FaraGen1.5](https://www.microsoft.com/en-us/research/articles/fara1-5-computer-use-agent/): observed interaction trajectories, coding-agent construction and iterative human testing.
- [Plato: Web Clone Bench](https://plato.so/research/web-clone-bench/): application exploration, domain expertise, QA and state-aware workflow tests.
- [REAL, sections 3.2–3.4](https://arxiv.org/html/2504.11543v1#S3): React/Next.js implementations with deterministic data and browser-local state. Chatter deliberately retains its shared Postgres backend instead.

These describe other systems. They do not establish measured fidelity for Chatter or disclose every vendor's internal reconstruction process.

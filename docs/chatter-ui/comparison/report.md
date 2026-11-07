# Chatter UI implementation and comparison

Historical evidence for the original increment; acceptance statements describe the scope tested then, not completion under the current [vertical completion policy](../README.md#vertical-completion-policy).

## Result

The bounded channel workflow is implemented over the existing PostgreSQL application: switch channels, read chronological top-level history, edit a plain-text draft, send once and observe the saved message after reload. The frontend has **12 passing browser tests** and the backend has **550 passing tests**. All nine required backend verification commands pass.

This is **not a pixel-identical recreation of the complete captured Slack screen**. Header/composer geometry and the main dark-theme structure are closely matched; source onboarding cards, account-specific sidebar sections, photos, exact icon paths and fixture content differ deliberately. Visual and behavioral evidence are separate below.

Implementation baseline: `12ae755` plus the unstaged/untracked working tree on 2026-11-06. No commit, stage, reset, revert or push was performed. Existing dirty changes were preserved; existing six-method backend implementation files were not changed. Implementation lives in `apps/chatter-web/`, with the isolated display/bootstrap wrapper and local launcher in `packages/chatter/src/chatter/{ui,dev}.py`.

## Capture conditions and evidence locations

Source and local baseline: **1280 × 720 CSS pixels, DPR 1, 100% zoom, en-US, dark theme**, same Ego/Chrome 156 browser. Viewport/DPR/scale were reapplied/asserted inside each local capture; fonts were awaited, and PNG dimensions were checked independently. Both use Asia/Calcutta browser time; seed dates differ intentionally. Composer focus and the five interaction states are matched. The pointer is outside app controls. Native source-only DPR-2 supplemental PNGs remain supplementary, not mixed into baseline comparison.

The source had a fresh synthetic Slack workspace, one human member, channel-created/join rows, onboarding cards and a Slackbot prompt. Chatter keeps its existing multi-user seed, channels, bot, permissions and frozen timestamps. It does not manufacture source onboarding events or replace the seed just to get a better image score.

### Reviewed local captures

| State | Local artifact | Observed result |
| --- | --- | --- |
| General | [general.png](states/general.png), [measurements](states/general.json) | Correct selected channel, three seeded top-level messages, empty focused composer. |
| Engineering | [engineering.png](states/engineering.png), [measurements](states/engineering.json) | Selection changes, three engineering messages only, bot identity displayed. |
| Draft | [draft.png](states/draft.png), [measurements](states/draft.json) | Approved synthetic text visible only in composer; Send enabled. |
| Sent | [sent.png](states/sent.png), [measurements](states/sent.json) | One matching message row, composer cleared, Send disabled again. |
| Reloaded | [reloaded.png](states/reloaded.png), [measurements](states/reloaded.json) | Same single matching row loaded from the backend after reload. |
| Narrow supplemental | [mobile.png](states/mobile.png), [measurements](states/mobile.json) | 390 × 844/DPR 1; no document overflow; sidebar/timeline/composer remain reachable. Not a source-matched mobile fidelity claim. |

All six local screenshots were visually inspected. They contain Chatter seed identities and approved synthetic text, no credentials or private channels' hidden contents. The authenticated browser injects Grammarly controls into both products; the white/green composer overlay in some captures is browser tooling, not shipped app UI. Those captures were not cosmetically retouched.

### Restricted source and difference artifacts

Source material and its derivatives have **not** been promoted into the public evidence tree. User approval covered the synthetic workspace/actions and visual review; redistribution rights for Slack artwork, captured CSS and extracted SVGs remain unconfirmed. Do not send these files to another agent/service or publish them without the applicable privacy/reuse review.

Repository-relative, ignored locations:

- Source pack: `.local/chatter-ui/capture-20261106T035627Z/reference/` — five PNGs, sanitized HTML, measured styles, state notes, manifest and review record; the pack checker passed.
- Native source supplemental: `.local/chatter-ui/capture-20261106T035627Z/supplemental-2x/` — general/engineering, 2560 × 1440 pixels at the same CSS viewport.
- CSS inspection: `.local/chatter-ui/css-reference-20261106T041750Z/` — three downloaded public stylesheet bodies and computed measurements; no source font/image/JavaScript runtime was imported.
- SVG inspection: `.local/chatter-ui/svg-inspection-20261106/` — five source icons extracted for reference only; not used by the app.
- Local capture originals: `.local/chatter-ui/local-demo-20261106/comparison/`.
- Actual source/local pairs and amplified difference images for **all five states**: `.local/chatter-ui/local-demo-20261106/comparison/diffs/`. `*-source-left-local-right.png` is a full-size pair; `*-difference-x3.png` is absolute RGB difference amplified 3×; `review-contact.png` assembles the five pairs. Originals were not overwritten.
- Offline comparison script: `.local/chatter-ui/local-demo-20261106/compare.py`, run with Pillow 12.0.0 in a temporary uv environment. Its `results.json` records image hashes and raw RGB error diagnostics. These are **not fidelity/completeness scores**: different fixtures/onboarding dominate the full-screen difference.

The five pairs and the general difference image were inspected after generation. Public evidence therefore includes the implementation screenshots, measured deltas, hashes and this report, but not a redistributable source pack or derivative difference PNGs. That is an explicit evidence-publication limitation, not a claim that those public artifacts exist.

## Measured matches and remaining differences

All five local baseline states have these stable regions; source values also remain stable across the five source states. Values are CSS pixels `(x, y, width, height)`.

| Region | Source | Chatter | Finding |
| --- | --- | --- | --- |
| Sidebar | `(71, 41, 289, 674)` | `(70, 40, 290, 676)` | Outer border/box is 1 px left/up, 1 px wider and 2 px taller. |
| Channel header | `(360, 41, 915, 49)` | `(360, 41, 915, 49)` | Exact region match. |
| Composer | `(380, 573, 875, 118)` | `(380, 573, 875, 118)` | Exact region match. |
| Editor | `(381, 612, 873, 38)` | `(381, 612, 873, 38)` | Exact region match. |
| Message text origin | `x=420` | `x=420` | Text column aligned; y differs with fixture content. |

- Channel background `#1a1d21`, composer `#222529`, message text `#d1d2d3`, author text `#f8f8f8`, 15 px text/22 px line height follow the measured theme. The purple rail/sidebar, selection and toolbar states are reconstructed in independently authored CSS, not served from captured bundles.
- Source uses proprietary `Slack-Lato`/fallbacks; Chatter uses independently licensed Lato, with explicit 400/700/900 weights and font synthesis disabled. Exact font shapes, line wraps, icon paths and avatar imagery are not claimed identical.
- The largest visual gap is the omitted source onboarding artwork and related empty-channel/join/Slackbot UI. The local history's upper blank area is not filled with fake images or fake backend messages. Chatter's short histories align near the composer and grow upward.
- Sidebar row positions/counts differ because the source has an offer banner, extra channels, DMs/apps/admin entries and account-specific controls. Chatter shows only its real visible channel list, with explicit unavailable text for excluded sections.
- Unsupported formatting/attachment/search/huddle/settings controls are disabled; the composer accepts plain text only. Custom line icons are authored in `src/icons.tsx`. Lato's full notice/license is copied to `public/lato-LICENSE.txt` and into the build.
- At narrow widths the rail/secondary tools collapse and long channel names truncate. Some disabled formatting tools clip rather than expanding the page; mobile interaction was inspected as a robustness check, not an independently matched source design.
- Source **Send was invoked once**, but its post-reload capture contains two matching rows with distinct timestamps. That anomaly is recorded in the private source pack; it was neither hidden nor reproduced in Chatter. Source uniqueness cannot be asserted. Chatter's exactly-one behavior is separately proven by SQL/browser tests.

## Functional verification

`tests/chatter.spec.ts` and `tests/states.spec.ts` use real, disposable PostgreSQL worlds and HTTP. They do not replace database persistence with browser storage. Browser tests isolate each world's HTTP endpoint, intercept only selected requests for deterministic fault/race scenarios, and use independent SQL snapshots for durable-write and unrelated-state assertions.

Covered:

1. Real channel switching; top-level chronological history; newest 100 with a visible older-history limitation.
2. Delayed old history cannot replace another channel's timeline.
3. Double/concurrent submit produces one `chat.postMessage` write, one durable matching row and a returned timestamp matching SQL and reload history. IDs, author, text and unchanged unrelated DB content are checked.
4. Explicitly rejected posts retain the draft and leave the entire database snapshot unchanged.
5. A committed write followed by a dropped response retains the draft, warns that it may already be saved, and never automatically retries.
6. A late successful send cannot corrupt another selected channel or a newer draft.
7. Invalid/hidden channels expose no hidden data; empty histories and empty channel-list pages are supported.
8. Failed/malformed history is recoverable; invalid timestamps cannot crash the timeline.
9. Owned-world stop/reset removes the world and restores seed content in a fresh world.
10. The development proxy rejects foreign Host/Origin/cross-site requests, keeps the credential out of browser requests and rejects source access to token-bearing test/config files and Markdown startup documentation.

Backend `test_ui.py` additionally covers bootstrap auth/public fields/same-world isolation, original-method behavior, exact launcher ownership/startup failure and real Uvicorn SIGTERM/SIGINT shutdown followed by an independent database-removal check.

## Final commands and results

Run from the repository root unless noted.

| Command | Result |
| --- | --- |
| `uv run python ~/pi/python-assessment/exercises/check22c.py` | PASS |
| `uv run python ~/pi/python-assessment/exercises/check22b.py` | PASS |
| `uv run python ~/pi/python-assessment/exercises/check21.py` | PASS |
| `uv run pytest -q` | **550 passed** |
| `uv run ruff check .` | PASS |
| `uv run ruff format --check .` | PASS |
| `uv run mypy` | PASS |
| `uv run ty check` | PASS |
| `docker build -t caseops-world:dev .` | PASS |
| `npm ci` in `apps/chatter-web` | PASS; optional macOS fsevents install-script approval warning, no approval required for these checks |
| `npm run typecheck` | PASS |
| `npm run format:check` | PASS |
| `npm run build` | PASS; Vite 8.3.6, 22 modules; JS 237.47 kB / 74.16 kB gzip, CSS 11.41 kB / 3.09 kB gzip |
| `npm test` | **12 passed**, 29.0 seconds |
| `npm audit` | **0 vulnerabilities** |
| Production license notices and built-asset credential/source-marker checks | PASS |

Final raw logs remain ignored:

- Backend: `.local/chatter-ui/implementation-checks/backend-final-20261106-104519-D08oE0/`; all nine exit codes are 0. Working-tree status was unchanged by verification; the additional wheel/JSON packaging check also passed.
- Frontend: `.local/chatter-ui/implementation-checks/frontend-config-final-NmrD4U/`; all six commands and the license/bundle checks pass.

A preceding final-backend run caught one strict `ty` redundant-condition diagnostic in the signal test's optional process guard. The process cleanup was structurally moved immediately after successful `Popen` creation (no ignored diagnostic or weakened assertion), then all nine commands were rerun successfully. Previous failed logs are retained. Earlier review also caught/fixed source-serving of token-bearing tests and out-of-range timestamp rendering; regression coverage is included.

Later frontend reruns refused to start when unrelated local applications took the earlier frontend ports; no tests ran in those refused attempts and those applications were left untouched. The user correctly identified the duplicated port literals. Both ports now have one authority: [`dev_config.json`](../../../packages/chatter/src/chatter/dev_config.json), consumed by Vite, Playwright, backend startup and test-world helpers. Proxy targets, security checks and test URLs derive from it. A launcher test substitutes a different JSON port and verifies it reaches Uvicorn; the wheel was also built/inspected to verify the JSON is packaged. The complete final browser suite passed after changing only the shared frontend-port value. The later server/config/test changes did not alter the browser-rendered JS/CSS build hashes used by the captured interface.

The manual Chatter servers were stopped after capture, and the test-managed frontend/backends were also torn down. No unrelated process/container was stopped. PostgreSQL itself remains running. See [run/stop/reset instructions](../../../apps/chatter-web/README.md) for a new session.

## Handoff and boundaries

- [Frontend README](../../../apps/chatter-web/README.md): install/start/stop/reset, shared port configuration, proxy security, bootstrap contract and test commands.
- [Product/design context](../../../apps/chatter-web/PRODUCT.md): bounded workflow, visual direction, architecture and exclusions.
- [Capture manifest](manifest.json): local image hashes and matched-state metadata.
- Frontend dependencies are pinned; no Next.js migration, UI framework, state library, animation library or production auth service was added.
- Shared schema-generated TypeScript was discussed but is **not implemented**. Current TypeScript types have runtime response parsers and real integration coverage. Backend-owned wire schemas plus deterministic generation/drift checks remain a separate improvement; ORM/table types alone would not describe the HTTP payloads.
- Production login, production hosting, realtime refresh, old-history pagination UI, threads/reactions UI, DMs/search/files/settings and automatic retry/idempotency keys remain outside this slice. A second manual send after an uncertain outcome is not guaranteed idempotent; the UI explicitly asks the user to check history first.
- Promotion of source/difference assets and exact proprietary-font/art reproduction remain blocked on reuse rights. No source credentials, cookies, storage dumps, source runtime bundles or captured page DOM/CSS are used as the application.

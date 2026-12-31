# Chatter web: the first plan

Written in November 2026. Much of what it leaves out, such as DMs and search, was built later.

## Register

product

## Platform

web

## Users and purpose

Local operators and agents use a disposable, seeded Chatter workspace. The browser and HTTP interfaces must act on the same PostgreSQL world. Implemented workflows include channels and direct/group conversations, people and read-only profiles, conversation creation/membership/details/archive management, older-history scrolling, plain-text posting, durable threads, reactions and reload persistence. The [vertical-1 capability checklist](verticals/01-acceptance.md#current-closeout) records current acceptance; implementation alone is not completion. Text-only message edit/delete is preserved vertical-2 work, not acceptance of that vertical.

## Reference and design principles

- Reconstruct the observed Slack dark workspace shell; avoid a generic chat redesign.
- Use measured geometry, colors, typography and selected/focus states. Preserve independently licensed asset substitutions and disclose their visual impact.
- Preserve the existing six-method backend contracts while implementing required vertical API behavior. No browser-only message persistence, duplicated writes, timestamp generation or speculative optimistic success.
- Keep the shipped interface small and working while completing each vertical under the [completion policy](README.md#vertical-completion-policy). Unimplemented controls stay disabled until connected; only the user can approve scope exclusions.
- Handle loading, empty, inaccessible, failed and uncertain-outcome states without losing drafts or revealing hidden data. Use keyboard-accessible controls, semantic labels, readable contrast and no decorative motion.

## Architecture

`api.ts` owns HTTP response parsing, channel pagination and wire-shape checks. `App.tsx` owns workspace loading, URL selection and per-channel draft/send state. `ChannelView.tsx` owns one selected channel's history and presentation. Its key and effect cleanup isolate late responses. Native fetch and React state suffice; no general repository interface, global-state library, speculative adapter layer or design-system dependency is introduced.

## Historical refinement sequence

The original refinement proceeded in this order, with independent verification for each logical step:

1. **Shell fidelity:** measured sidebar/header/message/composer styling, authored
   icons, and accessible hover/focus states; no fake source onboarding content.
2. **Older history:** automatically load cursor pages on upward scroll through
   the existing history method, preserving message order and visible position
   across retries/navigation. Fill initially underfilled pages without requiring
   a wheel or an otherwise impossible scroll.
3. **Threads:** open/read/page/reply using existing backend methods, with drafts
   and pending work isolated by channel + parent and persistence after reload.
4. **Reactions:** finite-registry picker, counts and current-user state; connect
   existing addition and the separately verified removal extension in SPEC.
5. **Integration:** combined workflows, keyboard/narrow states, full regressions
   and honest original-versus-implementation evidence.

The [feature reports](README.md#evidence-layout) record the historical acceptance and its limits. Existing architecture and the server-side credential proxy remain the baseline; new modules must earn their interface through real complexity/locality needs.

## Outside the historical increment

DMs, search, files, settings, message editing/deletion, realtime transport,
rich-text editing, production login, generated frontend wire types and rollout
infrastructure. Source onboarding artwork and transient Slackbot prompts are not
simulated backend messages. Restricted Slack source material remains local until
privacy/reuse review allows publication.

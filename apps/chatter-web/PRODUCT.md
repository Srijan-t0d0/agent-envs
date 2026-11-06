# Chatter web

## Register

product

## Platform

web

## Users and purpose

Local operators and agents use a disposable, seeded Chatter workspace. The browser and HTTP interfaces must act on the same PostgreSQL world. The current workflow is channel selection, reading top-level messages with older-history scrolling, plain-text posting, durable thread conversations, parent/reply reactions and reload persistence.

## Reference and design principles

- Reconstruct the observed Slack dark workspace shell; avoid a generic chat redesign.
- Use measured geometry, colors, typography and selected/focus states. Preserve independently licensed asset substitutions and disclose their visual impact.
- Preserve the existing six-method backend contracts; extend only the approved, specified subset below. No browser-only message persistence, duplicated writes, timestamp generation or speculative optimistic success.
- Keep the shipped interface small and working while expanding it one verified feature at a time. Unimplemented controls stay disabled or explicitly excluded until connected.
- Handle loading, empty, inaccessible, failed and uncertain-outcome states without losing drafts or revealing hidden data. Use keyboard-accessible controls, semantic labels, readable contrast and no decorative motion.

## Architecture

`api.ts` owns HTTP response parsing, channel pagination and wire-shape checks. `App.tsx` owns workspace loading, URL selection and per-channel draft/send state. `ChannelView.tsx` owns one selected channel's history and presentation. Its key and effect cleanup isolate late responses. Native fetch and React state suffice; no general repository interface, global-state library, speculative adapter layer or design-system dependency is introduced.

## Approved refinement sequence

Work proceeds in this order, with independent verification and a focused commit
for each completed logical step:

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

The detailed acceptance cases, model/role assignments and mandatory Ponytail,
codebase-design, React and review brief are in
[the implementation plan](../../docs/chatter-ui/implementation-plan.md).
The implementation plan records acceptance of the shell, history, thread and
reaction controls. Existing architecture and the
server-side credential proxy remain the baseline; new
modules must earn their interface through real complexity/locality needs.

## Deferred

DMs, search, files, settings, message editing/deletion, realtime transport,
rich-text editing, production login, generated frontend wire types and rollout
infrastructure. Source onboarding artwork and transient Slackbot prompts are not
simulated backend messages. Restricted Slack source material remains local until
privacy/reuse review allows publication.

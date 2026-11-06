# Chatter web

## Register

product

## Platform

web

## Users and purpose

Local operators and agents use a disposable, seeded Chatter workspace. The browser and HTTP interfaces must act on the same PostgreSQL world. The current workflow is channel selection, reading top-level messages, plain-text posting and reload persistence.

## Reference and design principles

- Reconstruct the observed Slack dark workspace shell; avoid a generic chat redesign.
- Use measured geometry, colors, typography and selected/focus states. Preserve independently licensed asset substitutions and disclose their visual impact.
- Keep the existing six-method backend interface authoritative. No browser-only message persistence, duplicated writes, timestamp generation or speculative optimistic success.
- Keep the interface small: channels, history and one plain-text composer. Unimplemented controls are disabled or explicitly excluded.
- Handle loading, empty, inaccessible, failed and uncertain-outcome states without losing drafts or revealing hidden data. Use keyboard-accessible controls, semantic labels, readable contrast and no decorative motion.

## Architecture

`api.ts` owns HTTP response parsing, channel pagination and wire-shape checks. `App.tsx` owns workspace loading, URL selection and per-channel draft/send state. `ChannelView.tsx` owns one selected channel's history and presentation. Its key and effect cleanup isolate late responses. Native fetch and React state suffice; no general repository interface, global-state library, speculative adapter layer or design-system dependency is introduced.

## Excluded

Threads/reaction UI, DMs, search, files, settings, realtime updates, rich-text editing, production login and rollout infrastructure. Source onboarding artwork and transient Slackbot prompts are not simulated backend messages.

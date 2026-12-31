# Chatter web in detail

The data that the web app reads at startup, and how each part behaves.

## Backend UI display contract

`chatter.ui.create_ui_app(url)` wraps `chatter.api.create_app(url)` with the public methods documented in [`SPEC.md`](../../packages/chatter/SPEC.md), and adds **GET `/ui/bootstrap`** plus authenticated internal group naming/atomic named sending, private-channel replacement and deleted-thread display reads. It accepts a valid Bearer header only. Missing, invalid or deactivated-account credentials return HTTP 401. Success returns:

```ts
{
  world_time: number; // Frozen world-clock Unix seconds, not the host clock.
  current_user_id: string;
  emoji_names: string[];
  users: Array<{
    id: string;
    name: string;
    real_name: string;
    display_name: string;
    is_bot: boolean;
    deleted: boolean;
    title: string;
    pronouns: string;
    status_text: string;
    status_emoji: string;
    status_expiration: number;
    presence: string;
    dnd_snooze_until: number;
  }>;
  recent_channels: string[];
  starred_channels: string[];
  muted_channels: string[];
  channel_notifications: Record<string, "all" | "mentions" | "nothing">;
  preferences: Preferences; // See Preferences in src/api.ts.
}
```

These display fields are read from the same world's user table, sorted emoji-name registry and persisted frozen clock. Profile local time uses `world_time` and the user's stored timezone offset; browser timezone and wall-clock passage do not change it. Recent conversation IDs are derived only from the caller's memberships and stored messages; the bootstrap includes no token or other users' private-conversation contents. Tests verify same-world changes and preserve `/api`'s existing Slack-shaped auth/errors. The endpoint is separate from the Slack-shaped methods and does not add a parallel state store.

## Current implementation limits

These are implementation descriptions, not approved vertical scope exclusions; see the [completion policy](../../docs/history/chatter-ui/README.md#vertical-completion-policy).

- Fetch all visible channel-list pages, including empty intermediate pages; show public and caller-visible private channels. Archived channels are loaded too: the sidebar leaves them out, and Browse channels lists them under the Archived filter. Public channels without membership remain listed but cannot be read/posted into.
- Initially display the newest history page chronologically; load older cursor pages on upward scroll while preserving the visible message. Underfilled pages load automatically until the timeline can scroll or history ends. Read failures offer explicit retry; thread replies remain outside the channel timeline.
- Open parent-first thread conversations through existing reply APIs; replies persist in Postgres and stay out of channel history. Existing-conversation thread drafts are persisted by identity/channel/parent; pending work stays in React, and confirmed replies remain visible if a subsequent read fails.
- Add/remove reactions on channel messages and thread replies through a finite, searchable world-registry picker. Counts and current-user selection follow confirmed server reads, shared across channel/thread views. Uncertain writes or failed refreshes offer read-only recovery, never automatic mutation retries. Native Unicode emoji are a display substitution, not a second registry.
- Put channel selection in `?channel=...`; inaccessible/unknown IDs produce an unavailable state without probing/displaying hidden channel information. Opening a thread draft adds its parent in `?thread=...` so that target can reopen after reload; threads opened through a message still reopen through the parent.
- No optimistic successful posts or automatic write retries. Keep drafts until confirmed success. An unconfirmed send may have committed: reload or reopen the relevant channel/thread and inspect its messages before manually retrying.
- Existing channel, DM and thread drafts persist in Postgres and appear in Drafts & sent. Revision checks prevent silent overwrites from another session; save failures keep local text with explicit recovery choices, not automatic mutation retries. Private `/ui/drafts` and `/ui/draft` reads/saves are separate from Slack's public API. `/ui/draft-send` posts and clears the submitted revision atomically. Wait for Saving draft to finish before closing or reloading; pending work and confirmed response display state remain in React.
- New message drafts have separate persisted IDs, recipients or channel targets, optional group names, exact text and revision/tombstone state. `?view=compose&compose=...` reopens that draft after reload. Recipient-only selections persist but appear in the draft list only once text is entered; multiple drafts can target the same conversation without replacing its ordinary draft. Private `/ui/compose-drafts`, `/ui/compose-draft` and `/ui/compose-send` share the authoritative world. Sending atomically creates/opens the conversation, applies a guarded group name, posts once and consumes only that compose draft. A lost response never triggers an automatic retry. Drafts & sent has Drafts, Scheduled and Sent tabs. Complete source/visual acceptance remains unfinished.
- Unsupported controls are visibly disabled and labeled unavailable; source account onboarding, proprietary art, Slackbot prompts, admin sections, avatars and some source sidebar entries are missing or substituted rather than faked.
- Source SVG geometry was inspectable, but extracted Slack assets/CSS are not shipped. Independently authored line icons and Fontsource Lato (OFL-1.1) are used. Runtime MIT notices are in `public/THIRD-PARTY-NOTICES.txt`; the full font license is in `public/lato-LICENSE.txt`. Both ship in the build.
- Frontend response shapes currently have explicit TypeScript/runtime checks; automatic OpenAPI/schema-to-TypeScript generation was discussed but is not implemented in this slice. Chatter's dynamic method route requires an explicit wire-schema source before safe generation; database table types are not a substitute for wire types.

See [comparison report](../../docs/history/chatter-ui/comparison/report.md) for actual captures, test results, source rights/review limits and remaining visual differences.

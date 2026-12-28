import {
  containsMessageLink,
  parseBlocks,
  sameBlocks,
  type RichBlocks,
} from "./rich-text";

export type Channel = {
  id: string;
  name: string;
  is_private: boolean;
  is_archived: boolean;
  is_member: boolean;
  num_members: number;
  created?: number;
  /** B1 (CH9): creator id for the channel intro. */
  creator?: string;
  is_im?: boolean;
  is_mpim?: boolean;
  group_display_name?: string;
  members?: string[];
  topic?: { value: string };
  purpose?: { value: string };
};
export type Reaction = { name: string; users: string[]; count: number };
export type ForwardSnapshot = {
  channel: string;
  ts: string;
  thread_ts: string | null;
  user: string;
  author_name: string;
  text: string;
  blocks: RichBlocks | null;
  kind: "im" | "channel";
  label: string;
  permalink: string;
  is_private: boolean;
  origin_deleted: boolean;
};
export type MessageTarget = Pick<
  ForwardSnapshot,
  "channel" | "ts" | "thread_ts"
>;
export type MessageLink = {
  source_channel: string;
  source_ts: string;
  source_thread_ts: string | null;
  permalink: string;
  label: string;
  preview: ForwardSnapshot | null;
  preview_enabled: boolean;
};
export type LiveMessage = {
  deleted?: false;
  user: string;
  text: string;
  blocks?: RichBlocks | null;
  forward_snapshot?: ForwardSnapshot | null;
  message_link?: MessageLink | null;
  ts: string;
  thread_ts?: string;
  reply_count?: number;
  reactions?: Reaction[];
  edited?: { user: string; ts: string };
  files?: ChatFile[];
  pinned_by?: string;
  is_starred?: boolean;
  /** Parity batch 3: a thread reply also sent to the channel (subtype thread_broadcast). */
  broadcast?: boolean;
  /** Parity batch 3: thread roots only — whether the viewer follows the thread. */
  subscribed?: boolean;
  /** B3 TH6: thread roots — ts of the newest reply. */
  latest_reply?: string;
} & (
  | { subtype?: undefined }
  | { subtype: "group_name"; old_name: string; name: string }
  | { subtype: "channel_name"; old_name: string; name: string }
  | { subtype: "group_topic"; topic: string }
  | { subtype: "channel_topic"; topic: string }
  | { subtype: "channel_purpose"; purpose: string }
  | {
      subtype:
        | "channel_join"
        | "channel_leave"
        | "channel_archive"
        | "channel_unarchive";
      inviter?: string;
    }
);
export type FileShare = { channel: string; ts: string; thread_ts?: string };
export type HostedFile = {
  id: string;
  mode: "hosted";
  name: string;
  title: string;
  mimetype: string;
  filetype: string;
  pretty_type: string;
  size: number;
  user: string;
  created: number;
  url_private: string;
  url_private_download: string;
  thumb_360?: string;
  shares: FileShare[];
};
export type ChatFile = HostedFile | { id: string; mode: "tombstone" };
export type DeletedMessage = {
  deleted: true;
  ts: string;
  thread_ts: string;
  reply_count: number;
};
export type Message = LiveMessage | DeletedMessage;
export type User = {
  id: string;
  name: string;
  real_name: string;
  is_bot: boolean;
  deleted: boolean;
  tz_offset?: number;
  tz_label?: string;
  is_owner?: boolean;
  is_primary_owner?: boolean;
  is_admin?: boolean;
  is_restricted?: boolean;
  is_ultra_restricted?: boolean;
  is_invited_user?: boolean;
  profile?: {
    display_name: string;
    title: string;
    phone: string;
    email: string;
    status_text: string;
    status_emoji: string;
    status_expiration?: number;
    pronouns?: string;
    name_pronunciation?: string;
    about_me?: string;
    start_date?: string;
  };
  invited_by?: string;
  invited_at?: number;
};
export type BootstrapUser = User & {
  display_name: string;
  title?: string;
  pronouns?: string;
  status_text?: string;
  status_emoji?: string;
  status_expiration?: number;
  presence?: "auto" | "away";
  dnd_snooze_until?: number;
};
export type Preferences = {
  theme: "dark" | "light" | "system";
  name_display: "real_name" | "display_name";
  time_format: "12h" | "24h";
  notifications: "all" | "mentions" | "nothing";
  mark_read: "where_left" | "newest_read" | "newest_unread";
  enter_behavior: "send" | "newline";
  vip_users: string[];
  timezone: string;
  // B5 (parity2): Notifications, Availability, Home, Language & region, Advanced.
  thread_replies?: boolean;
  vip_override?: boolean;
  activity_dms?: boolean;
  activity_all_posts?: boolean;
  activity_todos?: boolean;
  keywords?: string;
  reminder_time?: string;
  work_days?: "every_day" | "weekdays";
  work_start?: string;
  work_end?: string;
  home_show?: string[];
  sidebar_filter?: "active" | "unreads" | "mentions" | "all";
  language?: "en-US" | "en-GB";
  tz_auto?: boolean;
  cmd_f_search?: boolean;
  cmd_k_switcher?: boolean;
  search_sort?: "relevant" | "last_used";
  status_pause?: boolean;
};
export const defaultPreferences: Preferences = {
  theme: "dark",
  name_display: "real_name",
  time_format: "12h",
  notifications: "mentions",
  mark_read: "where_left",
  enter_behavior: "send",
  vip_users: [],
  timezone: "UTC",
};
export type Workspace = {
  team: string;
  userId: string;
  worldTime: number;
  users: BootstrapUser[];
  channels: Channel[];
  emojiNames: string[];
  recentChannels: string[];
  preferences: Preferences;
  /** Batch 4: conversation stars and notification prefs (bootstrap). */
  starredChannels?: string[];
  mutedChannels?: string[];
  channelNotifications?: Record<string, ChannelNotificationLevel>;
};
type ObjectValue = Record<string, unknown>;

function object(value: unknown): ObjectValue {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new Error("The server returned an invalid response.");
  }
  return value as ObjectValue;
}
function string(value: unknown): string {
  if (typeof value !== "string")
    throw new Error("The server returned an invalid response.");
  return value;
}
function array(value: unknown): unknown[] {
  if (!Array.isArray(value))
    throw new Error("The server returned an invalid response.");
  return value;
}
function number(value: unknown): number {
  if (typeof value !== "number" || !Number.isFinite(value))
    throw new Error("The server returned an invalid response.");
  return value;
}
function boolean(value: unknown): boolean {
  if (typeof value !== "boolean")
    throw new Error("The server returned an invalid response.");
  return value;
}
export class ApiRejection extends Error {}

export function isInvalidScheduleTime(reason: unknown) {
  return reason instanceof ApiRejection && reason.message === "invalid_time";
}

export type SavedDraft = {
  channel: string;
  thread_ts: string;
  text: string;
  blocks: RichBlocks | null;
  revision: number;
  /** World-clock microseconds of the last content save; 0 when unknown. */
  updated_us?: number;
};
export type ComposeDraft = {
  id: string;
  users: string[];
  channel: string;
  name: string;
  expected_name: string;
  text: string;
  blocks: RichBlocks | null;
  revision: number;
  deleted: boolean;
  message_link?: MessageLink | null;
  scheduled_id?: string | null;
  scheduled_revision?: number | null;
  thread_ts?: string;
  /** World-clock microseconds of the last content save; 0 when unknown. */
  updated_us?: number;
};
function updatedUs(value: unknown) {
  return typeof value === "number" && Number.isSafeInteger(value) && value > 0
    ? value
    : 0;
}
export function sameMessageLink(
  a: MessageLink | null | undefined,
  b: MessageLink | null | undefined,
) {
  if (!a || !b) return !a && !b;
  return (
    a.source_channel === b.source_channel &&
    a.source_ts === b.source_ts &&
    a.source_thread_ts === b.source_thread_ts &&
    a.permalink === b.permalink &&
    a.preview_enabled === b.preview_enabled
  );
}
export function sameComposeContent(a: ComposeDraft, b: ComposeDraft) {
  return (
    a.id === b.id &&
    a.channel === b.channel &&
    a.name === b.name &&
    a.expected_name === b.expected_name &&
    a.text === b.text &&
    a.deleted === b.deleted &&
    a.users.join(",") === b.users.join(",") &&
    sameMessageLink(a.message_link, b.message_link) &&
    sameBlocks(a.blocks, b.blocks)
  );
}
export class ComposeDraftConflict extends ApiRejection {
  constructor(public draft: ComposeDraft) {
    super("compose_draft_conflict");
  }
}
function composeDraft(value: unknown): ComposeDraft {
  const row = object(value);
  const users = array(row.users).map(string);
  const id = string(row.id);
  if (
    !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(
      id,
    ) ||
    new Set(users).size !== users.length ||
    users.length > 8 ||
    typeof row.revision !== "number" ||
    !Number.isSafeInteger(row.revision) ||
    row.revision < 0
  )
    throw new Error("Invalid new message draft.");
  return {
    id,
    users,
    channel: string(row.channel),
    name: string(row.name),
    expected_name: string(row.expected_name),
    text: string(row.text),
    blocks: parseBlocks(row.blocks),
    revision: row.revision,
    deleted: boolean(row.deleted),
    message_link:
      row.message_link == null ? null : messageLink(row.message_link),
    scheduled_id: row.scheduled_id == null ? null : string(row.scheduled_id),
    scheduled_revision:
      row.scheduled_revision == null ? null : number(row.scheduled_revision),
    thread_ts: row.thread_ts == null ? "" : string(row.thread_ts),
    updated_us: updatedUs(row.updated_us),
  };
}
export async function loadComposeDrafts(signal?: AbortSignal) {
  const body = await request("/ui/compose-drafts", { signal });
  if (body.ok !== true) throw new Error("Invalid new message drafts response.");
  const drafts = array(body.drafts).map(composeDraft);
  if (new Set(drafts.map((draft) => draft.id)).size !== drafts.length)
    throw new Error("Duplicate new message drafts.");
  return drafts;
}
export async function loadComposeDraft(id: string) {
  const body = await request(
    `/ui/compose-draft?${new URLSearchParams({ id })}`,
  );
  if (body.ok !== true) throw new Error("Invalid new message draft response.");
  const draft = composeDraft(body.draft);
  if (draft.id !== id) throw new Error("New message draft target changed.");
  return draft;
}
export async function saveComposeDraft(
  draft: ComposeDraft,
  removeLinkPreview = false,
) {
  const payload = {
    ...draft,
    ...(removeLinkPreview ? { remove_link_preview: true } : {}),
  };
  delete payload.message_link;
  const body = await request("/ui/compose-draft", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (body.ok !== true) throw new Error("Invalid new message draft response.");
  const saved = composeDraft(body.draft);
  if (
    saved.id !== draft.id ||
    saved.revision !== draft.revision + 1 ||
    !sameComposeContent(saved, draft)
  )
    throw new Error("New message draft save not confirmed.");
  return saved;
}
export async function sendComposeDraft(draft: ComposeDraft) {
  const payload = { ...draft };
  delete payload.message_link;
  const body = await request("/ui/compose-send", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (body.ok !== true) throw new Error("Invalid new message send response.");
  const posted = message(body.message);
  const cleared = composeDraft(body.draft);
  const channel = string(body.channel);
  if (
    posted.deleted ||
    (draft.blocks?.length
      ? !sameBlocks(posted.blocks, draft.blocks)
      : posted.text !== draft.text) ||
    body.ts !== posted.ts ||
    !channel ||
    (draft.channel && channel !== draft.channel) ||
    cleared.id !== draft.id ||
    cleared.revision !== draft.revision + 1 ||
    !cleared.deleted ||
    cleared.text !== "" ||
    cleared.blocks !== null
  )
    throw new Error("New message send not confirmed.");
  return { channel, posted, draft: cleared };
}
export class DraftConflict extends ApiRejection {
  constructor(public draft: SavedDraft) {
    super("draft_conflict");
  }
}
function savedDraft(value: unknown): SavedDraft {
  const row = object(value);
  const channel = string(row.channel);
  const thread_ts = string(row.thread_ts);
  if (
    !channel ||
    (thread_ts !== "" && !/^[0-9]+\.[0-9]{6}$/.test(thread_ts)) ||
    typeof row.revision !== "number" ||
    !Number.isSafeInteger(row.revision) ||
    row.revision < 0
  )
    throw new Error("Invalid saved draft.");
  return {
    channel,
    thread_ts,
    text: string(row.text),
    blocks: parseBlocks(row.blocks),
    revision: row.revision,
    updated_us: updatedUs(row.updated_us),
  };
}
export type ScheduledItem = {
  id: string;
  scheduled_message_id: string;
  user_id: string;
  channel_id: string;
  thread_ts: string | null;
  text: string;
  blocks: RichBlocks | null;
  author_text: string | null;
  post_at: number;
  date_created: number;
  revision: number;
  status: string;
  destination_available?: boolean;
  message_link?: MessageLink | null;
};
export type ScheduleClock = {
  world_time: number;
  recent_custom_time?: number | null;
  timezone: { name: string; label: string; offset: number };
};
export class ScheduledConflict extends ApiRejection {
  constructor(public scheduled: ScheduledItem) {
    super("scheduled_conflict");
  }
}
function scheduledItem(value: unknown): ScheduledItem {
  const row = object(value);
  return {
    id: string(row.id),
    scheduled_message_id: string(row.scheduled_message_id),
    user_id: string(row.user_id),
    channel_id: string(row.channel_id),
    thread_ts: row.thread_ts === null ? null : string(row.thread_ts),
    text: string(row.text),
    blocks: parseBlocks(row.blocks),
    author_text: row.author_text === null ? null : string(row.author_text),
    post_at: number(row.post_at),
    date_created: number(row.date_created),
    revision: number(row.revision),
    status: string(row.status),
    message_link:
      row.message_link == null ? null : messageLink(row.message_link),
    destination_available:
      row.destination_available === undefined
        ? undefined
        : boolean(row.destination_available),
  };
}
export async function loadSent(cursor?: string, signal?: AbortSignal) {
  const query = cursor ? `?${new URLSearchParams({ cursor })}` : "";
  const body = await request(`/ui/sent${query}`, { signal });
  if (body.ok !== true) throw new Error("Invalid sent response.");
  const timezone = object(body.timezone);
  const zone = string(timezone.name);
  const label = string(timezone.label);
  const offset = number(timezone.offset);
  const worldTime = number(body.world_time);
  if (
    !zone ||
    !label ||
    !Number.isSafeInteger(worldTime) ||
    !Number.isFinite(new Date(worldTime * 1000).getTime())
  )
    throw new Error("Invalid sent clock.");
  try {
    new Intl.DateTimeFormat("en-US", { timeZone: zone });
  } catch {
    throw new Error("Invalid sent timezone.");
  }
  const messages = array(body.messages).map((value) => {
    const row = object(value);
    const channel_id = string(row.channel_id);
    const thread_ts = row.thread_ts === null ? null : string(row.thread_ts);
    const posted = message(row.message);
    const child =
      posted.thread_ts !== undefined && posted.thread_ts !== posted.ts;
    // Root reply metadata can change between the bucket query and projection.
    if (
      child
        ? thread_ts !== posted.thread_ts
        : thread_ts !== null && thread_ts !== posted.ts
    )
      throw new Error("Invalid sent context.");
    if (
      !channel_id ||
      posted.deleted ||
      posted.subtype !== undefined ||
      (thread_ts !== null &&
        (!/^[0-9]+\.[0-9]{6}$/.test(thread_ts) ||
          !Number.isFinite(
            new Date(Number(thread_ts.split(".")[0]) * 1000).getTime(),
          ) ||
          BigInt(thread_ts.replace(".", "")) >
            BigInt(posted.ts.replace(".", ""))))
    )
      throw new Error("Invalid sent message.");
    return { channel_id, thread_ts, message: posted };
  });
  if (
    new Set(
      messages.map((item) =>
        JSON.stringify([item.channel_id, item.message.ts]),
      ),
    ).size !== messages.length
  )
    throw new Error("Duplicate sent message.");
  return {
    messages,
    next_cursor: string(body.next_cursor) || null,
    world_time: worldTime,
    timezone: { name: zone, label, offset },
  };
}
export async function loadScheduled(signal?: AbortSignal) {
  const body = await request("/ui/scheduled", { signal });
  if (body.ok !== true) throw new Error("Invalid scheduled response.");
  const timezone = object(body.timezone);
  return {
    messages: array(body.messages).map(scheduledItem),
    world_time: number(body.world_time),
    recent_custom_time:
      body.recent_custom_time == null ? null : number(body.recent_custom_time),
    timezone: {
      name: string(timezone.name),
      label: string(timezone.label),
      offset: number(timezone.offset),
    },
  };
}
async function scheduleRequest(path: string, payload: object) {
  const body = await request(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (body.ok !== true) throw new Error("Invalid scheduling response.");
  return body;
}
export type ScheduleDate = {
  date: string;
  time: string;
  remember_time?: boolean;
};
export async function scheduleDraft(draft: SavedDraft, when: ScheduleDate) {
  const body = await scheduleRequest("/ui/draft-schedule", {
    channel: draft.channel,
    ...(draft.thread_ts ? { thread_ts: draft.thread_ts } : {}),
    revision: draft.revision,
    ...when,
  });
  const cleared = savedDraft(body.draft);
  if (
    cleared.channel !== draft.channel ||
    cleared.thread_ts !== draft.thread_ts ||
    cleared.revision !== draft.revision + 1 ||
    cleared.text ||
    cleared.blocks !== null
  )
    throw new Error("Draft schedule not confirmed.");
  const scheduled = scheduledItem(body.scheduled);
  if (
    scheduled.channel_id !== draft.channel ||
    (scheduled.thread_ts ?? "") !== draft.thread_ts
  )
    throw new Error("Scheduled destination not confirmed.");
  return { scheduled, draft: cleared };
}
export async function scheduleComposeDraft(
  draft: ComposeDraft,
  when: ScheduleDate,
) {
  const body = await scheduleRequest("/ui/compose-draft-schedule", {
    id: draft.id,
    revision: draft.revision,
    ...when,
  });
  const cleared = composeDraft(body.draft);
  if (
    cleared.id !== draft.id ||
    cleared.revision !== draft.revision + 1 ||
    !cleared.deleted
  )
    throw new Error("New message schedule not confirmed.");
  const scheduled = scheduledItem(body.scheduled);
  const channel = string(body.channel);
  if (
    scheduled.channel_id !== channel ||
    (draft.channel && draft.channel !== channel)
  )
    throw new Error("Scheduled destination not confirmed.");
  return { scheduled, draft: cleared, channel };
}
export async function editScheduled(id: string, revision: number) {
  const body = await scheduleRequest("/ui/scheduled-edit", { id, revision });
  const scheduled = scheduledItem(body.scheduled);
  const draft = composeDraft(body.draft);
  if (scheduled.id !== id || draft.id !== id || draft.scheduled_id !== id)
    throw new Error("Scheduled edit not confirmed.");
  return { scheduled, draft };
}
export async function updateScheduled(
  id: string,
  revision: number,
  draft_revision: number,
) {
  const body = await scheduleRequest("/ui/scheduled-update", {
    id,
    revision,
    draft_revision,
  });
  const scheduled = scheduledItem(body.scheduled);
  const draft = composeDraft(body.draft);
  if (scheduled.id !== id || draft.id !== id)
    throw new Error("Scheduled update not confirmed.");
  return { scheduled, draft };
}
export async function rescheduleScheduled(
  id: string,
  revision: number,
  when: ScheduleDate,
) {
  const body = await scheduleRequest("/ui/scheduled-reschedule", {
    id,
    revision,
    ...when,
  });
  const scheduled = scheduledItem(body.scheduled);
  if (scheduled.id !== id) throw new Error("Reschedule not confirmed.");
  return scheduled;
}
export async function sendScheduled(
  id: string,
  revision: number,
  draft_revision?: number,
) {
  const body = await scheduleRequest("/ui/scheduled-send", {
    id,
    revision,
    ...(draft_revision === undefined ? {} : { draft_revision }),
  });
  const posted = message(body.message);
  if (posted.deleted || body.ts !== posted.ts)
    throw new Error("Scheduled send not confirmed.");
  return {
    channel: string(body.channel),
    ts: string(body.ts),
    message: posted,
    ...(body.draft === undefined ? {} : { draft: composeDraft(body.draft) }),
  };
}
export async function cancelScheduled(
  id: string,
  revision: number,
  draft_revision?: number,
) {
  const body = await scheduleRequest("/ui/scheduled-cancel", {
    id,
    revision,
    ...(draft_revision === undefined ? {} : { draft_revision }),
  });
  const draft = composeDraft(body.draft);
  if (draft.id !== id) throw new Error("Schedule cancellation not confirmed.");
  return draft;
}
export async function deleteScheduled(id: string, revision: number) {
  await scheduleRequest("/ui/scheduled-delete", { id, revision });
}

export async function loadDrafts(signal?: AbortSignal): Promise<SavedDraft[]> {
  const body = await request("/ui/drafts", { signal });
  if (body.ok !== true) throw new Error("Invalid draft response.");
  const drafts = array(body.drafts).map(savedDraft);
  if (
    new Set(
      drafts.map((draft) => JSON.stringify([draft.channel, draft.thread_ts])),
    ).size !== drafts.length
  )
    throw new Error("Duplicate saved drafts.");
  return drafts;
}
export async function loadDraft(channel: string, thread_ts = "") {
  const query = new URLSearchParams({ channel, thread_ts });
  const body = await request(`/ui/draft?${query}`);
  if (body.ok !== true) throw new Error("Invalid draft response.");
  const draft = savedDraft(body.draft);
  if (draft.channel !== channel || draft.thread_ts !== thread_ts)
    throw new Error("Draft target changed.");
  return draft;
}
export async function saveDraft(draft: SavedDraft): Promise<SavedDraft> {
  const body = await request("/ui/draft", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(draft),
  });
  if (body.ok !== true) throw new Error("Invalid draft response.");
  const saved = savedDraft(body.draft);
  if (
    saved.channel !== draft.channel ||
    saved.thread_ts !== draft.thread_ts ||
    saved.text !== draft.text ||
    !sameBlocks(saved.blocks, draft.blocks) ||
    saved.revision !== draft.revision + 1
  )
    throw new Error("Draft save could not be confirmed.");
  return saved;
}

async function request(
  path: string,
  options?: RequestInit,
): Promise<ObjectValue> {
  const response = await fetch(path, options);
  if (!response.ok)
    throw new Error(
      `The server could not complete the request (${response.status}).`,
    );
  const body = object(await response.json());
  if (body.ok === false) {
    const error = string(body.error).trim() || "The server returned an error.";
    if (error === "draft_conflict") {
      const draft = object(body.draft);
      if (typeof draft.id === "string")
        throw new ComposeDraftConflict(composeDraft(draft));
      throw new DraftConflict(savedDraft(draft));
    }
    if (error === "scheduled_conflict")
      throw new ScheduledConflict(scheduledItem(body.scheduled));
    const details = Array.isArray(body.errors)
      ? body.errors
          .map((value) => {
            const row = object(value);
            return `${string(row.user)}: ${string(row.error)}`;
          })
          .join(", ")
      : "";
    throw new ApiRejection(details ? `${error} (${details})` : error);
  }
  if (path.startsWith("/api/") && body.ok !== true)
    throw new Error("Invalid API response.");
  return body;
}
function forwardSnapshot(value: unknown): ForwardSnapshot {
  const row = object(value);
  const ts = string(row.ts);
  if (
    !Object.hasOwn(row, "blocks") ||
    row.blocks === undefined ||
    !Object.hasOwn(row, "thread_ts") ||
    row.thread_ts === undefined ||
    !/^[0-9]+\.[0-9]{6}$/.test(ts) ||
    !Number.isFinite(new Date(Number(ts.split(".")[0]) * 1000).getTime()) ||
    (row.thread_ts !== null &&
      (typeof row.thread_ts !== "string" ||
        !/^[0-9]+\.[0-9]{6}$/.test(row.thread_ts) ||
        !Number.isFinite(
          new Date(Number(row.thread_ts.split(".")[0]) * 1000).getTime(),
        ) ||
        BigInt(row.thread_ts.replace(".", "")) >
          BigInt(ts.replace(".", "")))) ||
    (row.kind !== "im" && row.kind !== "channel")
  )
    throw new Error("Invalid forwarded message.");
  const result: ForwardSnapshot = {
    channel: string(row.channel),
    ts,
    thread_ts: row.thread_ts === null ? null : string(row.thread_ts),
    user: string(row.user),
    author_name: string(row.author_name),
    text: string(row.text),
    blocks: parseBlocks(row.blocks),
    kind: row.kind,
    label: string(row.label),
    permalink: string(row.permalink),
    is_private: boolean(row.is_private),
    origin_deleted: boolean(row.origin_deleted),
  };
  if (!result.channel || !result.user || !result.label)
    throw new Error("Invalid forwarded message.");
  return result;
}
function messageLink(value: unknown): MessageLink {
  const row = object(value);
  const source_ts = string(row.source_ts);
  const source_thread_ts =
    row.source_thread_ts === null ? null : string(row.source_thread_ts);
  const validTs = (ts: string) =>
    /^[0-9]+\.[0-9]{6}$/.test(ts) &&
    Number.isFinite(new Date(Number(ts.split(".")[0]) * 1000).getTime());
  if (
    !validTs(source_ts) ||
    (source_thread_ts !== null &&
      (!validTs(source_thread_ts) ||
        BigInt(source_thread_ts.replace(".", "")) >=
          BigInt(source_ts.replace(".", ""))))
  )
    throw new Error("Invalid message link.");
  const result: MessageLink = {
    source_channel: string(row.source_channel),
    source_ts,
    source_thread_ts,
    permalink: string(row.permalink),
    label: string(row.label),
    preview: row.preview === null ? null : forwardSnapshot(row.preview),
    preview_enabled: boolean(row.preview_enabled),
  };
  if (
    !result.source_channel ||
    !result.permalink ||
    !result.label ||
    (!result.preview_enabled && result.preview)
  )
    throw new Error("Invalid message link.");
  return result;
}
// Keep file URLs same-origin so the local proxy authenticates them.
function localUrl(value: unknown): string {
  const url = new URL(string(value), window.location.origin);
  return url.pathname + url.search;
}
function chatFile(value: unknown): ChatFile {
  const row = object(value);
  const id = string(row.id);
  if (!id) throw new Error("Invalid file.");
  if (row.mode === "tombstone") return { id, mode: "tombstone" };
  const shares: FileShare[] = [];
  for (const scope of Object.values(object(row.shares ?? {})))
    for (const [channel, items] of Object.entries(object(scope)))
      for (const item of array(items)) {
        const share = object(item);
        shares.push({
          channel,
          ts: string(share.ts),
          ...(share.thread_ts ? { thread_ts: string(share.thread_ts) } : {}),
        });
      }
  return {
    id,
    mode: "hosted",
    name: string(row.name),
    title: string(row.title),
    mimetype: string(row.mimetype),
    filetype: string(row.filetype),
    pretty_type: string(row.pretty_type),
    size: Number(row.size) || 0,
    user: string(row.user),
    created: Number(row.created) || 0,
    url_private: localUrl(row.url_private),
    url_private_download: localUrl(row.url_private_download),
    ...(row.thumb_360 ? { thumb_360: localUrl(row.thumb_360) } : {}),
    shares,
  };
}
export async function uploadFile(
  file: File,
  signal?: AbortSignal,
): Promise<HostedFile> {
  const form = new FormData();
  form.append("file", file, file.name);
  form.append("filename", file.name);
  const body = await request("/api/files.upload", {
    method: "POST",
    body: form,
    signal,
  });
  const uploaded = chatFile(body.file);
  if (uploaded.mode !== "hosted") throw new Error("Upload not confirmed.");
  return uploaded;
}
export async function deleteFile(id: string): Promise<void> {
  await request("/api/files.delete", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ file: id }),
  });
}
export async function listFiles(signal?: AbortSignal): Promise<HostedFile[]> {
  const body = await request("/api/files.list?count=1000", { signal });
  return array(body.files)
    .map(chatFile)
    .filter((file): file is HostedFile => file.mode === "hosted");
}
function message(value: unknown): Message {
  const row = object(value);
  const ts = string(row.ts);
  if (
    !/^[0-9]+\.[0-9]{6}$/.test(ts) ||
    !Number.isFinite(new Date(Number(ts.split(".")[0]) * 1000).getTime())
  ) {
    throw new Error("Invalid message timestamp.");
  }
  if (
    row.reply_count !== undefined &&
    (typeof row.reply_count !== "number" ||
      !Number.isSafeInteger(row.reply_count) ||
      row.reply_count < 0)
  )
    throw new Error("Invalid reply count.");
  if (row.deleted === true) {
    if (
      Object.keys(row).some(
        (key) => !["ts", "thread_ts", "deleted", "reply_count"].includes(key),
      ) ||
      row.thread_ts !== ts ||
      typeof row.reply_count !== "number"
    )
      throw new Error("Invalid deleted message.");
    return { ts, thread_ts: ts, deleted: true, reply_count: row.reply_count };
  }
  if (row.deleted !== undefined && row.deleted !== false)
    throw new Error("Invalid message deletion state.");
  const reactions =
    row.reactions === undefined
      ? []
      : array(row.reactions).map((value) => {
          const reaction = object(value);
          const name = string(reaction.name);
          const users = array(reaction.users).map(string);
          if (
            !name ||
            new Set(users).size !== users.length ||
            reaction.count !== users.length ||
            !users.length
          )
            throw new Error("Invalid reaction.");
          return { name, users, count: users.length };
        });
  if (
    new Set(reactions.map((reaction) => reaction.name)).size !==
    reactions.length
  )
    throw new Error("Invalid reaction groups.");
  if (
    row.subtype !== undefined &&
    row.subtype !== "thread_broadcast" &&
    row.subtype !== "group_name" &&
    row.subtype !== "group_topic" &&
    row.subtype !== "channel_name" &&
    row.subtype !== "channel_topic" &&
    row.subtype !== "channel_purpose" &&
    row.subtype !== "channel_join" &&
    row.subtype !== "channel_leave" &&
    row.subtype !== "channel_archive" &&
    row.subtype !== "channel_unarchive"
  )
    throw new Error("Invalid message subtype.");
  return {
    reactions,
    ...(row.subtype === "group_name" || row.subtype === "channel_name"
      ? {
          subtype: row.subtype,
          old_name: string(row.old_name),
          name: string(row.name),
        }
      : row.subtype === "group_topic" || row.subtype === "channel_topic"
        ? { subtype: row.subtype, topic: string(row.topic) }
        : row.subtype === "channel_purpose"
          ? { subtype: row.subtype, purpose: string(row.purpose) }
          : row.subtype === "channel_join" ||
              row.subtype === "channel_leave" ||
              row.subtype === "channel_archive" ||
              row.subtype === "channel_unarchive"
            ? {
                subtype: row.subtype,
                ...(typeof row.inviter === "string"
                  ? { inviter: row.inviter }
                  : {}),
              }
            : {}),
    user: string(row.user),
    text: string(row.text),
    blocks: parseBlocks(row.blocks),
    ...(Array.isArray(row.files) ? { files: row.files.map(chatFile) } : {}),
    ...(Object.hasOwn(row, "message_link")
      ? {
          message_link:
            row.message_link === null ? null : messageLink(row.message_link),
        }
      : {}),
    ...(Object.hasOwn(row, "forward_snapshot")
      ? {
          forward_snapshot:
            row.forward_snapshot === null
              ? null
              : forwardSnapshot(row.forward_snapshot),
        }
      : Array.isArray(row.attachments) && row.attachments.length === 0
        ? { forward_snapshot: null }
        : {}),
    ts,
    ...(row.edited === undefined
      ? {}
      : {
          edited: {
            user: string(object(row.edited).user),
            ts: string(object(row.edited).ts),
          },
        }),
    ...(row.thread_ts === undefined
      ? {}
      : { thread_ts: string(row.thread_ts) }),
    ...(row.reply_count === undefined
      ? {}
      : { reply_count: row.reply_count as number }),
    ...(typeof row.pinned_by === "string" ? { pinned_by: row.pinned_by } : {}),
    ...(row.is_starred === true ? { is_starred: true } : {}),
    ...(row.subtype === "thread_broadcast" ? { broadcast: true } : {}),
    ...(typeof row.subscribed === "boolean"
      ? { subscribed: row.subscribed }
      : {}),
    ...(typeof row.latest_reply === "string"
      ? { latest_reply: row.latest_reply }
      : {}),
  };
}
async function channels(signal: AbortSignal): Promise<Channel[]> {
  const rows: Channel[] = [];
  const seen = new Set<string>();
  let cursor = "";
  do {
    const query = new URLSearchParams({
      limit: "100",
      exclude_archived: "false",
      types: "public_channel,private_channel,im,mpim",
      cursor,
    });
    const body = await request(`/api/conversations.list?${query}`, { signal });
    rows.push(
      ...array(body.channels).map((value) => {
        const row = object(value);
        if (
          typeof row.num_members !== "number" ||
          !Number.isInteger(row.num_members) ||
          row.num_members < 0
        ) {
          throw new Error("Invalid channel member count.");
        }
        return {
          id: string(row.id),
          name: string(row.name),
          is_private: boolean(row.is_private),
          is_archived: boolean(row.is_archived),
          is_member: boolean(row.is_member),
          num_members: row.num_members,
          ...(typeof row.created === "number" ? { created: row.created } : {}),
          ...(typeof row.creator === "string" ? { creator: row.creator } : {}),
          ...(row.topic === undefined
            ? {}
            : { topic: { value: string(object(row.topic).value) } }),
          ...(row.purpose === undefined
            ? {}
            : { purpose: { value: string(object(row.purpose).value) } }),
          ...(row.is_im === undefined ? {} : { is_im: boolean(row.is_im) }),
          ...(row.is_mpim === undefined
            ? {}
            : { is_mpim: boolean(row.is_mpim) }),
          ...(row.group_display_name === undefined
            ? {}
            : { group_display_name: string(row.group_display_name) }),
          ...(row.members === undefined
            ? {}
            : { members: array(row.members).map(string) }),
        };
      }),
    );
    cursor = string(object(body.response_metadata).next_cursor);
    if (cursor && seen.has(cursor))
      throw new Error("The server repeated a channel page.");
    seen.add(cursor);
  } while (cursor);
  return rows;
}
function user(value: unknown): User {
  const row = object(value);
  if (typeof row.tz_offset !== "number" || !Number.isSafeInteger(row.tz_offset))
    throw new Error("Invalid timezone offset.");
  return {
    tz_offset: row.tz_offset,
    tz_label: string(row.tz_label),
    is_owner: boolean(row.is_owner),
    is_primary_owner: boolean(row.is_primary_owner),
    is_admin: boolean(row.is_admin),
    is_restricted: boolean(row.is_restricted),
    is_ultra_restricted: boolean(row.is_ultra_restricted),
    ...(row.is_invited_user === undefined
      ? {}
      : { is_invited_user: boolean(row.is_invited_user) }),
    ...(typeof row.invited_by === "string"
      ? { invited_by: row.invited_by }
      : {}),
    ...(typeof row.invited_at === "number"
      ? { invited_at: row.invited_at }
      : {}),
    id: string(row.id),
    name: string(row.name),
    real_name: string(row.real_name),
    is_bot: boolean(row.is_bot),
    deleted: boolean(row.deleted),
    ...(row.profile === undefined
      ? {}
      : (() => {
          const profile = object(row.profile);
          return {
            profile: {
              display_name: string(profile.display_name),
              title: string(profile.title),
              phone: string(profile.phone),
              email: string(profile.email),
              status_text: string(profile.status_text),
              status_emoji: string(profile.status_emoji),
              status_expiration: Number(profile.status_expiration ?? 0),
              pronouns: string(profile.pronouns ?? ""),
              name_pronunciation: string(profile.name_pronunciation ?? ""),
              about_me: string(profile.about_me ?? ""),
              start_date: string(profile.start_date ?? ""),
            },
          };
        })()),
  };
}
export async function loadPeople(signal: AbortSignal): Promise<User[]> {
  const result: User[] = [];
  const seen = new Set<string>();
  let cursor = "";
  do {
    const body = await request(
      `/api/users.list?${new URLSearchParams({ limit: "100", cursor })}`,
      { signal },
    );
    result.push(...array(body.members).map(user));
    cursor = string(object(body.response_metadata).next_cursor);
    if (cursor && seen.has(cursor))
      throw new Error("The server repeated a people page.");
    seen.add(cursor);
  } while (cursor);
  return result;
}
export async function loadProfile(
  id: string,
  signal: AbortSignal,
): Promise<User> {
  const body = await request(
    `/api/users.info?${new URLSearchParams({ user: id })}`,
    { signal },
  );
  return user(body.user);
}
export async function loadDetails(
  id: string,
  signal: AbortSignal,
): Promise<{ created: number; creator: string; members: string[] }> {
  async function allMembers() {
    const members: string[] = [];
    const seen = new Set<string>();
    let cursor = "";
    do {
      const body = await request(
        `/api/conversations.members?${new URLSearchParams({ channel: id, limit: "100", cursor })}`,
        { signal },
      );
      members.push(...array(body.members).map(string));
      cursor = string(object(body.response_metadata).next_cursor);
      if (cursor && seen.has(cursor))
        throw new Error("The server repeated a members page.");
      seen.add(cursor);
    } while (cursor);
    return members;
  }
  const [response, members] = await Promise.all([
    request(`/api/conversations.info?${new URLSearchParams({ channel: id })}`, {
      signal,
    }),
    allMembers(),
  ]);
  const info = object(response.channel);
  if (typeof info.created !== "number")
    throw new Error("Invalid creation date.");
  return { created: info.created, creator: string(info.creator), members };
}
export async function manageChannel(
  method: string,
  args: Record<string, unknown>,
): Promise<string | undefined> {
  // B1 (CH2, CH3): Slack's admin-only channel actions live on /ui routes.
  if (method === "delete" || method === "convertToPrivate") {
    await jsonPost(
      method === "delete"
        ? "/ui/channel-delete"
        : "/ui/channel-convert-private",
      { channel: args.channel },
    );
    return undefined;
  }
  const body = await request(`/api/conversations.${method}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(args),
  });
  if (
    ["create", "join", "invite", "rename", "setTopic", "setPurpose"].includes(
      method,
    )
  ) {
    const id = string(object(body.channel).id);
    if (typeof args.channel === "string" && id !== args.channel)
      throw new Error("Unconfirmed channel response.");
    return id;
  }
  return undefined;
}
export async function replacePrivateChannel(
  channel: string,
  users: string[],
): Promise<string> {
  const body = await request("/ui/replace-private-channel", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ channel, users }),
  });
  if (body.ok !== true) throw new Error("Invalid replacement response.");
  const fresh = object(body.channel);
  const archived = object(body.archived);
  const id = string(fresh.id);
  if (
    !id ||
    id === channel ||
    string(archived.id) !== channel ||
    !string(fresh.name) ||
    !string(archived.name)
  )
    throw new Error("Unconfirmed replacement response.");
  return id;
}
export async function openDmResult(
  users: string[],
  preventCreation = false,
): Promise<{ id: string; created: boolean }> {
  const body = await request("/api/conversations.open", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      users: users.join(","),
      prevent_creation: preventCreation,
    }),
  });
  return { id: string(object(body.channel).id), created: body.no_op !== true };
}
export async function openDm(
  users: string[],
  preventCreation = false,
): Promise<string> {
  return (await openDmResult(users, preventCreation)).id;
}
export async function setGroupName(
  channel: string,
  name: string,
  onlyIfEmpty = false,
  expectedName?: string,
): Promise<void> {
  const body = await request("/ui/group-name", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      channel,
      name,
      only_if_empty: onlyIfEmpty,
      expected_name: expectedName,
    }),
  });
  if (body.ok !== true || body.channel !== channel || body.name !== name.trim())
    throw new Error("Unconfirmed group name response.");
}
export async function loadWorkspace(signal: AbortSignal): Promise<Workspace> {
  const [listed, identity, bootstrap] = await Promise.all([
    channels(signal),
    request("/api/auth.test", { signal }),
    request("/ui/bootstrap", { signal }),
  ]);
  const userId = string(identity.user_id);
  if (
    typeof bootstrap.world_time !== "number" ||
    !Number.isSafeInteger(bootstrap.world_time) ||
    !Number.isFinite(new Date(bootstrap.world_time * 1000).getTime())
  )
    throw new Error("Invalid workspace time.");
  if (bootstrap.current_user_id !== userId)
    throw new Error("Workspace identity mismatch.");
  return {
    team: string(identity.team),
    userId,
    worldTime: bootstrap.world_time,
    emojiNames: array(bootstrap.emoji_names).map(string),
    recentChannels: array(bootstrap.recent_channels).map(string),
    starredChannels: array(bootstrap.starred_channels ?? []).map(string),
    mutedChannels: array(bootstrap.muted_channels ?? []).map(string),
    channelNotifications: object(
      bootstrap.channel_notifications ?? {},
    ) as Record<string, ChannelNotificationLevel>,
    preferences: {
      ...defaultPreferences,
      ...(object(bootstrap.preferences ?? {}) as Partial<Preferences>),
    },
    channels: listed,
    users: array(bootstrap.users).map((value) => {
      const user = object(value);
      return {
        id: string(user.id),
        name: string(user.name),
        real_name: string(user.real_name),
        display_name: string(user.display_name),
        is_bot: boolean(user.is_bot),
        deleted: boolean(user.deleted),
        title: string(user.title ?? ""),
        pronouns: string(user.pronouns ?? ""),
        status_text: string(user.status_text ?? ""),
        status_emoji: string(user.status_emoji ?? ""),
        status_expiration: Number(user.status_expiration ?? 0),
        presence: user.presence === "away" ? "away" : "auto",
        dnd_snooze_until: Number(user.dnd_snooze_until ?? 0),
      };
    }),
  };
}
export async function loadHistory(
  channel: string,
  cursor = "",
  signal?: AbortSignal,
): Promise<{ messages: Message[]; hasMore: boolean; nextCursor: string }> {
  const query = new URLSearchParams({ channel, limit: "100", cursor });
  const body = await request(`/ui/history?${query}`, { signal });
  if (body.ok !== true) throw new Error("Invalid history response.");
  return {
    messages: array(body.messages)
      .map(message)
      .filter(
        (m) =>
          !m.thread_ts || m.thread_ts === m.ts || (!m.deleted && m.broadcast),
      )
      .reverse(),
    hasMore: boolean(body.has_more),
    nextCursor: string(object(body.response_metadata).next_cursor),
  };
}
export async function loadReplies(
  channel: string,
  ts: string,
  cursor = "",
  signal?: AbortSignal,
): Promise<{ messages: Message[]; nextCursor: string }> {
  const query = new URLSearchParams({ channel, ts, cursor, limit: "100" });
  const body = await request(`/ui/replies?${query}`, { signal });
  if (body.ok !== true) throw new Error("Invalid replies response.");
  return {
    messages: array(body.messages).map(message),
    nextCursor: string(object(body.response_metadata).next_cursor),
  };
}
export async function updateMessage(
  channel: string,
  ts: string,
  text: string,
  blocks: RichBlocks | null = null,
  removeForward = false,
): Promise<LiveMessage> {
  const body = await request("/api/chat.update", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      channel,
      ts,
      ...(blocks?.length ? { blocks } : { text, blocks: [] }),
      ...(removeForward ? { attachments: [] } : {}),
    }),
  });
  const updated = message(body.message);
  if (
    updated.deleted ||
    body.channel !== channel ||
    body.ts !== ts ||
    updated.ts !== ts ||
    (removeForward && updated.forward_snapshot !== null) ||
    body.text !== updated.text ||
    (blocks?.length
      ? !sameBlocks(updated.blocks, blocks)
      : updated.text !== text)
  )
    throw new Error("Unconfirmed message update response.");
  return updated;
}

export async function forwardMessage(
  source_channel: string,
  source_ts: string,
  channel: string,
  text: string,
  blocks: RichBlocks | null,
  expectedProvenance?: Pick<ForwardSnapshot, "channel" | "ts">,
) {
  const body = await request("/ui/forward", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ source_channel, source_ts, channel, text, blocks }),
  });
  const posted = message(body.message);
  if (
    body.ok !== true ||
    posted.deleted ||
    body.channel !== channel ||
    body.ts !== posted.ts ||
    !posted.forward_snapshot ||
    !(
      (posted.forward_snapshot.channel === source_channel &&
        posted.forward_snapshot.ts === source_ts) ||
      (expectedProvenance &&
        posted.forward_snapshot.channel === expectedProvenance.channel &&
        posted.forward_snapshot.ts === expectedProvenance.ts)
    ) ||
    (blocks?.length ? !sameBlocks(posted.blocks, blocks) : posted.text !== text)
  )
    throw new Error("Unconfirmed forward response.");
  return { channel, posted };
}

export type ForwardScheduleIntent = {
  source_channel: string;
  source_ts: string;
  source_thread_ts: string | null;
  channel: string;
  text: string;
  blocks: RichBlocks | null;
  id: string;
  when: ScheduleDate;
  timezone: string;
  expectedProvenance?: Pick<ForwardSnapshot, "channel" | "ts" | "thread_ts">;
};
export function matchesForwardSchedule(
  scheduled: ScheduledItem,
  intent: ForwardScheduleIntent,
): boolean {
  const {
    source_channel,
    source_ts,
    source_thread_ts,
    channel,
    text,
    blocks,
    id,
    when,
    timezone,
    expectedProvenance,
  } = intent;
  const link = scheduled.message_link;
  const preview = link?.preview;
  if (
    scheduled.id !== id ||
    scheduled.channel_id !== channel ||
    scheduled.thread_ts !== null ||
    scheduled.status !== "pending" ||
    scheduled.revision !== 0 ||
    !link?.preview_enabled ||
    !preview ||
    link.source_channel !== source_channel ||
    link.source_ts !== source_ts ||
    link.source_thread_ts !== source_thread_ts ||
    !(
      (preview.channel === source_channel && preview.ts === source_ts) ||
      (expectedProvenance &&
        preview.channel === expectedProvenance.channel &&
        preview.ts === expectedProvenance.ts)
    )
  )
    return false;
  const direct = preview.channel === source_channel && preview.ts === source_ts;
  if (
    preview.thread_ts !==
    (direct ? source_thread_ts : expectedProvenance?.thread_ts)
  )
    return false;
  try {
    const url = new URL(link.permalink);
    if (
      !/^https?:$/.test(url.protocol) ||
      url.pathname !==
        `/archives/${source_channel}/p${source_ts.replace(".", "")}` ||
      url.hash ||
      (source_thread_ts === null
        ? url.search !== ""
        : url.searchParams.size !== 2 ||
          url.searchParams.get("thread_ts") !== source_thread_ts ||
          url.searchParams.get("cid") !== source_channel)
    )
      return false;
    const parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: timezone,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    }).formatToParts(new Date(scheduled.post_at * 1000));
    const part = (type: string) =>
      parts.find((value) => value.type === type)?.value;
    if (
      !Number.isInteger(scheduled.post_at) ||
      scheduled.post_at % 60 !== 0 ||
      `${part("year")}-${part("month")}-${part("day")}` !== when.date ||
      `${part("hour")}:${part("minute")}` !== when.time
    )
      return false;
  } catch {
    return false;
  }
  const expected: RichBlocks = blocks?.length
    ? [...blocks]
    : text
      ? [
          {
            type: "rich_text",
            elements: [
              { type: "rich_text_section", elements: [{ type: "text", text }] },
            ],
          },
        ]
      : [];
  if (!containsMessageLink(text, expected, link.permalink))
    expected.push({
      type: "rich_text",
      elements: [
        {
          type: "rich_text_section",
          elements: [{ type: "link", url: link.permalink }],
        },
      ],
    });
  return sameBlocks(scheduled.blocks, expected);
}
export async function scheduleForwardMessage(intent: ForwardScheduleIntent) {
  const { source_channel, source_ts, channel, text, blocks, id, when } = intent;
  const body = await request("/ui/forward", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      source_channel,
      source_ts,
      channel,
      text,
      blocks,
      id,
      ...when,
    }),
  });
  const scheduled = scheduledItem(body.scheduled);
  if (body.ok !== true || !matchesForwardSchedule(scheduled, intent))
    throw new Error("Unconfirmed forward schedule response.");
  return scheduled;
}

export async function deleteMessage(
  channel: string,
  ts: string,
): Promise<void> {
  const body = await request("/api/chat.delete", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ channel, ts }),
  });
  if (body.channel !== channel || body.ts !== ts)
    throw new Error("Unconfirmed message deletion response.");
}

export async function mutateReaction(
  channel: string,
  timestamp: string,
  name: string,
  remove: boolean,
): Promise<void> {
  await request(`/api/reactions.${remove ? "remove" : "add"}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ channel, timestamp, name }),
  });
}
export async function postNamedGroup(
  channel: string,
  text: string,
  name: string,
): Promise<LiveMessage> {
  const body = await request("/ui/group-send", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ channel, text, name, expected_name: "" }),
  });
  const posted = message(body.message);
  if (
    body.ok !== true ||
    posted.deleted ||
    body.channel !== channel ||
    body.ts !== posted.ts ||
    posted.text !== text
  )
    throw new Error("Unconfirmed message response.");
  return posted;
}

export async function postMessage(
  channel: string,
  text: string,
  threadTs?: string,
  draft?: SavedDraft,
  fileIds: string[] = [],
): Promise<LiveMessage> {
  // Parity batch 3 (F5): the thread composer's "Also send to #channel".
  const broadcast = Boolean(
    threadTs && replyBroadcast.has(`${channel}:${threadTs}`),
  );
  const body = await request(
    draft
      ? broadcast
        ? "/ui/draft-send-broadcast"
        : "/ui/draft-send"
      : "/api/chat.postMessage",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        channel,
        text,
        ...(threadTs ? { thread_ts: threadTs } : {}),
        ...(broadcast && !draft ? { reply_broadcast: true } : {}),
        ...(draft ? { revision: draft.revision, blocks: draft.blocks } : {}),
        ...(fileIds.length ? { file_ids: fileIds } : {}),
      }),
    },
  );
  if (draft) {
    const cleared = savedDraft(body.draft);
    if (
      cleared.channel !== channel ||
      cleared.thread_ts !== (threadTs ?? "") ||
      cleared.text !== "" ||
      cleared.blocks !== null ||
      cleared.revision !== draft.revision + 1
    )
      throw new Error("Draft send could not be confirmed.");
  }
  const posted = message(body.message);
  if (
    posted.deleted ||
    body.channel !== channel ||
    body.ts !== posted.ts ||
    (draft &&
      (draft.blocks?.length
        ? !sameBlocks(posted.blocks, draft.blocks)
        : posted.text !== text)) ||
    (threadTs && posted.thread_ts !== threadTs)
  )
    throw new Error("Unconfirmed message response.");
  if (broadcast) replyBroadcast.delete(`${channel}:${threadTs}`);
  return posted;
}

export type ReadState = {
  last_read: string;
  unread_count: number;
  mention_count: number;
  /** Real unread @mentions (DMs included); muted DMs badge only these. */
  at_mention_count: number;
  latest: string;
  signature: string;
};
export type ActivityItem = {
  kind: "mention" | "thread_reply" | "dm" | "reaction";
  channel: string;
  ts: string;
  thread_ts: string | null;
  user: string;
  text: string;
  unread: boolean;
  /** Batch 6: reaction entries only. */
  reaction?: string;
  reaction_id?: number;
};
export type ActivityFilter =
  | "all"
  | "dms"
  | "mentions"
  | "threads"
  | "reactions";
/** Batch 6: per-row mark read/unread, or every unread entry of a tab. */
export async function markActivity(items: ActivityItem[], read: boolean) {
  await request("/ui/activity-mark", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ items, read }),
  });
}
export async function markAllActivity(filter: ActivityFilter) {
  await request("/ui/activity-mark", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ all: true, filter }),
  });
}
export async function loadUpdates(
  signal?: AbortSignal,
): Promise<{ channels: Record<string, ReadState>; activityUnread: number }> {
  const body = await request("/ui/updates", { signal });
  const channels: Record<string, ReadState> = {};
  for (const [id, value] of Object.entries(object(body.channels))) {
    const row = object(value);
    channels[id] = {
      last_read: string(row.last_read),
      unread_count: number(row.unread_count),
      mention_count: number(row.mention_count),
      at_mention_count:
        typeof row.at_mention_count === "number"
          ? row.at_mention_count
          : number(row.mention_count),
      latest: string(row.latest),
      signature: string(row.signature),
    };
  }
  return { channels, activityUnread: number(body.activity_unread) };
}
export async function markConversation(channel: string, ts: string) {
  await request("/api/conversations.mark", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ channel, ts }),
  });
}
export async function markThread(channel: string, thread_ts: string) {
  await request("/ui/thread-mark", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ channel, thread_ts }),
  });
}
export async function loadActivity(
  filter: ActivityFilter,
  signal?: AbortSignal,
): Promise<ActivityItem[]> {
  const body = await request(`/ui/activity?filter=${filter}`, { signal });
  return array(body.items).map((value) => {
    const row = object(value);
    return {
      kind:
        row.kind === "mention" || row.kind === "dm" || row.kind === "reaction"
          ? row.kind
          : "thread_reply",
      channel: string(row.channel),
      ts: string(row.ts),
      thread_ts:
        row.thread_ts === null || row.thread_ts === undefined
          ? null
          : string(row.thread_ts),
      user: string(row.user),
      text: string(row.text),
      unread: boolean(row.unread),
      ...(row.kind === "reaction"
        ? {
            reaction: string(row.reaction),
            reaction_id: number(row.reaction_id),
          }
        : {}),
    };
  });
}
/** Timestamp one microsecond before ts: the boundary that leaves ts unread. */
export function tsBefore(ts: string): string {
  const value = BigInt(ts.replace(".", "")) - 1n;
  return `${value / 1_000_000n}.${(value % 1_000_000n).toString().padStart(6, "0")}`;
}

// V5 lean: Slack-shaped search over the caller's conversations.
export type SearchMatch = {
  channel: string;
  ts: string;
  thread_ts: string | null;
  user: string;
  text: string;
  blocks: RichBlocks | null;
  permalink: string;
};
export type SearchPaging = { page: number; pages: number; total: number };
export type SearchSort = "score" | "newest" | "oldest";
export async function searchMessages(
  query: string,
  page = 1,
  count = 20,
  signal?: AbortSignal,
  sort?: SearchSort,
): Promise<{ matches: SearchMatch[]; paging: SearchPaging }> {
  const params = new URLSearchParams({
    query,
    page: String(page),
    count: String(count),
  });
  // Batch 6: Most relevant / Newest / Oldest.
  if (sort === "score") params.set("sort", "score");
  if (sort === "oldest") params.set("sort_dir", "asc");
  const body = await request(`/api/search.messages?${params}`, { signal });
  const messages = object(body.messages);
  const paging = object(messages.paging);
  return {
    matches: array(messages.matches).map((value) => {
      const row = object(value);
      return {
        channel: string(object(row.channel).id),
        ts: string(row.ts),
        thread_ts: typeof row.thread_ts === "string" ? row.thread_ts : null,
        user: string(row.user),
        text: string(row.text),
        blocks: parseBlocks(row.blocks),
        permalink: string(row.permalink),
      };
    }),
    paging: {
      page: number(paging.page),
      pages: number(paging.pages),
      total: number(paging.total),
    },
  };
}
export async function searchFiles(
  query: string,
  signal?: AbortSignal,
): Promise<HostedFile[]> {
  const params = new URLSearchParams({ query, count: "100" });
  const body = await request(`/api/search.files?${params}`, { signal });
  return array(object(body.files).matches)
    .map(chatFile)
    .filter((file): file is HostedFile => file.mode === "hosted");
}

// V6 lean: saved items (stars), pins and reminders.
function jsonPost(path: string, body: Record<string, unknown>) {
  return request(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}
async function tolerate(action: Promise<unknown>, harmless: string) {
  try {
    await action;
  } catch (reason) {
    if (!(reason instanceof ApiRejection && reason.message === harmless))
      throw reason;
  }
}
export async function setSaved(
  channel: string,
  timestamp: string,
  saved: boolean,
) {
  // Already in the requested state counts as success (idempotent).
  await tolerate(
    jsonPost(`/api/stars.${saved ? "add" : "remove"}`, { channel, timestamp }),
    saved ? "already_starred" : "not_starred",
  );
}
export async function setSavedCompleted(
  channel: string,
  timestamp: string,
  completed: boolean,
  todo?: boolean,
) {
  await jsonPost("/ui/saved-state", {
    channel,
    timestamp,
    completed,
    ...(todo === undefined ? {} : { todo }),
  });
}
/** Batch 6: move a saved item between the To-dos (todo) and Saved views. */
export async function setTodoKind(
  channel: string,
  timestamp: string,
  todo: boolean,
) {
  await jsonPost("/ui/saved-state", { channel, timestamp, todo });
}
/** Batch 6: "todo" = To-dos view, "saved" = Saved view, "all" = both (legacy Later). */
export type SavedKind = "all" | "todo" | "saved";
export type SavedState = "in_progress" | "completed";
export type SavedEntry = {
  channel: string;
  ts: string;
  unavailable: boolean;
  thread_ts: string | null;
  user: string;
  text: string;
  blocks: RichBlocks | null;
  date_saved: number;
  todo?: boolean;
  completed?: boolean;
};
export async function loadSaved(
  state: SavedState | "all",
  signal?: AbortSignal,
  kind: SavedKind = "all",
): Promise<{ items: SavedEntry[]; counts: Record<SavedState, number> }> {
  const body = await request(`/ui/saved?state=${state}&kind=${kind}`, {
    signal,
  });
  const counts = object(body.counts);
  return {
    counts: {
      in_progress: number(counts.in_progress),
      completed: number(counts.completed),
    },
    items: array(body.items).map((value) => {
      const row = object(value);
      const m = object(row.message);
      return {
        channel: string(row.channel),
        ts: string(m.ts),
        unavailable: m.unavailable === true,
        thread_ts:
          typeof m.thread_ts === "string" && m.thread_ts !== m.ts
            ? m.thread_ts
            : null,
        user: typeof m.user === "string" ? m.user : "",
        text: typeof m.text === "string" ? m.text : "",
        blocks: parseBlocks(m.blocks),
        date_saved: number(row.date_saved),
        todo: row.todo === true,
        completed: row.state === "completed",
      };
    }),
  };
}
export async function setPinned(
  channel: string,
  timestamp: string,
  pinned: boolean,
) {
  await tolerate(
    jsonPost(`/api/pins.${pinned ? "add" : "remove"}`, { channel, timestamp }),
    pinned ? "already_pinned" : "no_pin",
  );
}
export type PinEntry = {
  ts: string;
  thread_ts: string | null;
  user: string;
  text: string;
  created_by: string;
};
export async function loadPins(
  channel: string,
  signal?: AbortSignal,
): Promise<PinEntry[]> {
  const body = await request(
    `/api/pins.list?channel=${encodeURIComponent(channel)}`,
    { signal },
  );
  return array(body.items).map((value) => {
    const row = object(value);
    const m = object(row.message);
    return {
      ts: string(m.ts),
      thread_ts:
        typeof m.thread_ts === "string" && m.thread_ts !== m.ts
          ? m.thread_ts
          : null,
      user: string(m.user),
      text: string(m.text),
      created_by: string(row.created_by),
    };
  });
}
export type ReminderEntry = {
  id: string;
  text: string;
  time: number;
  complete_ts: number;
  channel?: string;
  ts?: string;
};
function reminder(value: unknown): ReminderEntry {
  const row = object(value);
  return {
    id: string(row.id),
    text: string(row.text),
    time: number(row.time),
    complete_ts: number(row.complete_ts),
    ...(typeof row.channel === "string"
      ? { channel: row.channel, ts: string(row.ts) }
      : {}),
  };
}
export async function addReminder(
  text: string,
  time: string,
  target?: { channel: string; ts: string },
) {
  const body = await jsonPost("/api/reminders.add", {
    text,
    time,
    ...(target ?? {}),
  });
  return reminder(body.reminder);
}
export async function loadReminders(
  signal?: AbortSignal,
): Promise<ReminderEntry[]> {
  const body = await request("/api/reminders.list", { signal });
  return array(body.reminders).map(reminder);
}
export async function completeReminder(id: string) {
  await jsonPost("/api/reminders.complete", { reminder: id });
}
export async function deleteReminder(id: string) {
  await jsonPost("/api/reminders.delete", { reminder: id });
}
export async function rescheduleReminder(id: string, time: string) {
  return reminder(
    (await jsonPost("/ui/reminder-reschedule", { reminder: id, time }))
      .reminder,
  );
}

// V7 lean: identity and preferences.
export type ProfileFields = Partial<{
  real_name: string;
  display_name: string;
  title: string;
  pronouns: string;
  phone: string;
  status_text: string;
  status_emoji: string;
  status_expiration: number;
  name_pronunciation: string;
  about_me: string;
  start_date: string;
}>;
// Batch 7: Invite People to the workspace; each address becomes a pending member.
export async function inviteToWorkspace(emails: string[]): Promise<User[]> {
  const body = await jsonPost("/ui/invite", { emails });
  return Array.isArray(body.invited) ? (body.invited as User[]) : [];
}
export async function setOwnProfile(profile: ProfileFields) {
  await jsonPost("/api/users.profile.set", { profile });
}
export async function setOwnPresence(presence: "auto" | "away") {
  await jsonPost("/api/users.setPresence", { presence });
}
export async function setSnooze(num_minutes: number) {
  await jsonPost("/api/dnd.setSnooze", { num_minutes });
}
export async function endSnooze() {
  await tolerate(jsonPost("/api/dnd.endSnooze", {}), "snooze_not_active");
}
export async function savePreferences(
  changes: Partial<Preferences>,
): Promise<Preferences> {
  const body = await jsonPost("/ui/preferences", changes);
  return {
    ...defaultPreferences,
    ...(object(body.preferences) as Partial<Preferences>),
  };
}

// Parity batch 2 (D8): More actions › Copy link.
export async function getPermalink(
  channel: string,
  ts: string,
): Promise<string> {
  const params = new URLSearchParams({ channel, message_ts: ts });
  const body = await request(`/api/chat.getPermalink?${params}`);
  return string(body.permalink);
}

// Batch 1: sidebar state (closed DMs). Returns the DMs currently hidden.
export async function loadClosedConversations(
  signal?: AbortSignal,
): Promise<string[]> {
  const body = await request("/ui/sidebar", { signal });
  return array(body.closed).map(string);
}
export async function setConversationClosed(
  channel: string,
  closed: boolean,
): Promise<string[]> {
  const body = await request("/ui/sidebar", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ channel, closed }),
  });
  return array(body.closed).map(string);
}

// Parity batch 4: conversation stars (stars.add with only `channel`) and
// per-conversation notification prefs (private /ui/channel-prefs).
export type ChannelNotificationLevel =
  | "default"
  | "all"
  | "mentions"
  | "nothing";
export type ChannelPrefs = {
  channel: string;
  starred: boolean;
  notifications: ChannelNotificationLevel;
  muted: boolean;
  // B1 (CH4): temporary mute end (seconds) and Advanced settings flags.
  muted_until?: number | null;
  desktop?: boolean;
  mobile?: boolean;
  badge_all?: boolean;
  follow_threads?: boolean;
};
function channelPrefs(value: unknown): ChannelPrefs {
  const prefs = object(value);
  return {
    channel: string(prefs.channel),
    starred: prefs.starred === true,
    notifications: (["all", "mentions", "nothing"].includes(
      prefs.notifications as string,
    )
      ? prefs.notifications
      : "default") as ChannelNotificationLevel,
    muted: prefs.muted === true,
    muted_until:
      typeof prefs.muted_until === "number" ? prefs.muted_until : null,
    desktop: prefs.desktop !== false,
    mobile: prefs.mobile !== false,
    badge_all: prefs.badge_all === true,
    follow_threads: prefs.follow_threads === true,
  };
}
export async function loadChannelPrefs(
  channel: string,
  signal?: AbortSignal,
): Promise<ChannelPrefs> {
  const body = await request(
    `/ui/channel-prefs?${new URLSearchParams({ channel })}`,
    { signal },
  );
  return channelPrefs(body.prefs);
}
export async function saveChannelPrefs(
  channel: string,
  changes: Partial<Omit<ChannelPrefs, "channel" | "starred">> & {
    mute_for?: "1h" | "tomorrow";
  },
): Promise<ChannelPrefs> {
  const body = await jsonPost("/ui/channel-prefs", { channel, ...changes });
  return channelPrefs(body.prefs);
}
export async function setChannelStarred(channel: string, starred: boolean) {
  await tolerate(
    jsonPost(`/api/stars.${starred ? "add" : "remove"}`, { channel }),
    starred ? "already_starred" : "not_starred",
  );
}
/** Slack-style conversation link: <team url>archives/<channel>. */
export async function conversationLink(channel: string): Promise<string> {
  const body = await request("/api/team.info");
  const url = string(object(body.team).url) || "https://chatter.test/";
  return `${url.replace(/\/?$/, "/")}archives/${channel}`;
}

// --- Parity batch 3: thread follow state, Threads view, reply_broadcast ---
const replyBroadcast = new Set<string>();
/** The thread composer's "Also send to #channel" state, read by postMessage. */
export function setReplyBroadcast(
  channel: string,
  threadTs: string,
  on: boolean,
) {
  if (on) replyBroadcast.add(`${channel}:${threadTs}`);
  else replyBroadcast.delete(`${channel}:${threadTs}`);
}
export async function setThreadFollowing(
  channel: string,
  thread_ts: string,
  following: boolean,
): Promise<boolean> {
  const body = await request("/ui/thread-subscription", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ channel, thread_ts, following }),
  });
  return body.following === true;
}
export async function markThreadUnread(
  channel: string,
  thread_ts: string,
  ts: string,
) {
  await request("/ui/thread-unread", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ channel, thread_ts, ts }),
  });
}
export type FollowedThread = {
  channel: string;
  thread_ts: string;
  root: Message;
  replies: Message[];
  reply_count: number;
  latest_reply: string;
  unread_count: number;
};
export async function loadThreads(
  signal?: AbortSignal,
): Promise<{ threads: FollowedThread[]; unreadThreads: number }> {
  const body = await request("/ui/threads", { signal });
  return {
    unreadThreads: number(body.unread_threads),
    threads: array(body.threads).map((value) => {
      const row = object(value);
      return {
        channel: string(row.channel),
        thread_ts: string(row.thread_ts),
        root: message(row.root),
        replies: array(row.replies).map(message),
        reply_count: number(row.reply_count),
        latest_reply: string(row.latest_reply),
        unread_count: number(row.unread_count),
      };
    }),
  };
}
/** Inline reply from the Threads view (no saved draft). */
export async function postThreadReply(
  channel: string,
  thread_ts: string,
  text: string,
  blocks: RichBlocks | null,
  broadcast: boolean,
): Promise<LiveMessage> {
  const body = await request("/api/chat.postMessage", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      channel,
      thread_ts,
      ...(blocks?.length ? { blocks } : { text }),
      ...(broadcast ? { reply_broadcast: true } : {}),
    }),
  });
  const posted = message(body.message);
  if (
    posted.deleted ||
    body.channel !== channel ||
    posted.thread_ts !== thread_ts
  )
    throw new Error("Unconfirmed message response.");
  return posted;
}

// B4 (AT1–AT6): To-dos (free-text to-dos, due dates, Clean up) and Activity Clear.
export type TodoEntry = SavedEntry & {
  /** Free-text to-dos only (Add To-do dialog); message to-dos have none. */
  id?: string;
  /** Earliest open reminder (unix seconds), 0 when none. */
  due: number;
  overdue: boolean;
};
export async function loadTodos(signal?: AbortSignal): Promise<TodoEntry[]> {
  const body = await request("/ui/saved?state=all&kind=todo", { signal });
  return array(body.items).map((value) => {
    const row = object(value);
    const base = {
      date_saved: number(row.date_saved),
      todo: true,
      completed: row.state === "completed",
      due: number(row.due ?? 0),
      overdue: row.overdue === true,
    };
    if (row.type === "todo")
      return {
        ...base,
        id: string(row.id),
        channel: "",
        ts: "",
        unavailable: false,
        thread_ts: null,
        user: "",
        text: string(row.text),
        blocks: null,
      };
    const m = object(row.message);
    return {
      ...base,
      channel: string(row.channel),
      ts: string(m.ts),
      unavailable: m.unavailable === true,
      thread_ts:
        typeof m.thread_ts === "string" && m.thread_ts !== m.ts
          ? m.thread_ts
          : null,
      user: typeof m.user === "string" ? m.user : "",
      text: typeof m.text === "string" ? m.text : "",
      blocks: parseBlocks(m.blocks),
    };
  });
}
export async function addTodo(text: string, time?: string) {
  return string(
    (await jsonPost("/ui/todo-add", { text, ...(time ? { time } : {}) })).id,
  );
}
export async function updateTodo(
  id: string,
  change: { completed: boolean } | { clear: true },
) {
  await jsonPost("/ui/todo-update", { id, ...change });
}
export type TodoCleanup =
  | "move_to_saved"
  | "complete"
  | "clear"
  | "remove_deleted";
export async function cleanupTodos(
  action: TodoCleanup,
  scope = "all",
): Promise<number> {
  return number(
    (await jsonPost("/ui/todo-cleanup", { action, scope })).changed,
  );
}
export type ActivityRow = ActivityItem & { cleared?: boolean };
export async function loadActivityRows(
  filter: ActivityFilter,
  cleared: boolean,
  signal?: AbortSignal,
): Promise<ActivityRow[]> {
  const body = await request(
    `/ui/activity?filter=${filter}${cleared ? "&cleared=1" : ""}`,
    { signal },
  );
  return array(body.items).map((value) => {
    const row = object(value);
    return {
      kind:
        row.kind === "mention" || row.kind === "dm" || row.kind === "reaction"
          ? row.kind
          : "thread_reply",
      channel: string(row.channel),
      ts: string(row.ts),
      thread_ts:
        row.thread_ts === null || row.thread_ts === undefined
          ? null
          : string(row.thread_ts),
      user: string(row.user),
      text: string(row.text),
      unread: boolean(row.unread),
      cleared: row.cleared === true,
      ...(row.kind === "reaction"
        ? {
            reaction: string(row.reaction),
            reaction_id: number(row.reaction_id),
          }
        : {}),
    };
  });
}
export async function clearActivity(items: ActivityItem[], cleared = true) {
  await jsonPost("/ui/activity-clear", { items, cleared });
}
export async function clearActivityBefore(ts: string) {
  await jsonPost("/ui/activity-clear", { before: ts });
}

// --- B6 (composer & threads): reply channel copy (TH1) ---
/** "Send reply to this channel" (true) / "Remove reply from channel…" (false) for an own thread reply. */
export async function setReplyChannelCopy(
  channel: string,
  ts: string,
  broadcast: boolean,
): Promise<LiveMessage> {
  const body = await jsonPost("/ui/reply-broadcast", {
    channel,
    ts,
    broadcast,
  });
  const updated = message(body.message);
  if (updated.deleted) throw new Error("Unconfirmed message response.");
  return updated;
}
/** B4 (AT6): reminders with the reminded message's text and author. */
export type ReminderRow = ReminderEntry & {
  message?: { user: string; text: string; unavailable: boolean };
};
export async function loadReminderRows(
  signal?: AbortSignal,
): Promise<ReminderRow[]> {
  const body = await request("/ui/reminders", { signal });
  return array(body.reminders).map((value) => {
    const row = object(value);
    const m =
      row.message && typeof row.message === "object"
        ? object(row.message)
        : null;
    return {
      id: string(row.id),
      text: string(row.text),
      time: number(row.time),
      complete_ts: number(row.complete_ts),
      ...(typeof row.channel === "string"
        ? { channel: row.channel, ts: string(row.ts) }
        : {}),
      ...(m
        ? {
            message: {
              user: typeof m.user === "string" ? m.user : "",
              text: typeof m.text === "string" ? m.text : "",
              unavailable: m.unavailable === true,
            },
          }
        : {}),
    };
  });
}
/** B6 (CO3): upload a snippet and, optionally, share it with a comment (files.upload channels/initial_comment). */
export async function uploadSnippet(
  file: File,
  title: string,
  share?: { channel: string; comment: string; threadTs?: string },
): Promise<HostedFile> {
  const form = new FormData();
  form.append("file", file, file.name);
  form.append("filename", file.name);
  if (title) form.append("title", title);
  if (share) {
    form.append("channels", share.channel);
    if (share.comment) form.append("initial_comment", share.comment);
    if (share.threadTs) form.append("thread_ts", share.threadTs);
  }
  const body = await request("/api/files.upload", {
    method: "POST",
    body: form,
  });
  const uploaded = chatFile(body.file);
  if (uploaded.mode !== "hosted") throw new Error("Upload not confirmed.");
  return uploaded;
}

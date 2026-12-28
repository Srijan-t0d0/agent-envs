// Posting: new messages, thread replies, forwards and the Sent list.
import { jsonPost, request } from "./client";
import {
  type SavedDraft,
  type ScheduledItem,
  savedDraft,
  scheduledItem,
} from "./draft-shapes";
import {
  type ForwardSnapshot,
  type LiveMessage,
  message,
} from "./message-shapes";
import { type ScheduleDate } from "./scheduling";
import { array, number, object, string } from "./values";
import { type RichBlocks, containsMessageLink, sameBlocks } from "../rich-text";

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

export async function forwardMessage(
  source_channel: string,
  source_ts: string,
  channel: string,
  text: string,
  blocks: RichBlocks | null,
  expectedProvenance?: Pick<ForwardSnapshot, "channel" | "ts">,
) {
  const body = await jsonPost("/ui/forward", {
    source_channel,
    source_ts,
    channel,
    text,
    blocks,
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
  const body = await jsonPost("/ui/forward", {
    source_channel,
    source_ts,
    channel,
    text,
    blocks,
    id,
    ...when,
  });
  const scheduled = scheduledItem(body.scheduled);
  if (body.ok !== true || !matchesForwardSchedule(scheduled, intent))
    throw new Error("Unconfirmed forward schedule response.");
  return scheduled;
}

export async function postMessage(
  channel: string,
  text: string,
  threadTs?: string,
  draft?: SavedDraft,
  fileIds: string[] = [],
): Promise<LiveMessage> {
  // The thread composer's "Also send to #channel".
  const broadcast = Boolean(
    threadTs && replyBroadcast.has(`${channel}:${threadTs}`),
  );
  const body = await jsonPost(
    draft
      ? broadcast
        ? "/ui/draft-send-broadcast"
        : "/ui/draft-send"
      : "/api/chat.postMessage",
    {
      channel,
      text,
      ...(threadTs ? { thread_ts: threadTs } : {}),
      ...(broadcast && !draft ? { reply_broadcast: true } : {}),
      ...(draft ? { revision: draft.revision, blocks: draft.blocks } : {}),
      ...(fileIds.length ? { file_ids: fileIds } : {}),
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

/** Inline reply from the Threads view (no saved draft). */
export async function postThreadReply(
  channel: string,
  thread_ts: string,
  text: string,
  blocks: RichBlocks | null,
  broadcast: boolean,
): Promise<LiveMessage> {
  const body = await jsonPost("/api/chat.postMessage", {
    channel,
    thread_ts,
    ...(blocks?.length ? { blocks } : { text }),
    ...(broadcast ? { reply_broadcast: true } : {}),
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

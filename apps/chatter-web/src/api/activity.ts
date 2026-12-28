// Read state, the Activity list and followed threads.
import { jsonPost, request } from "./client";
import { type Message, message } from "./message-shapes";
import { array, boolean, number, object, string } from "./values";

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
  /** Reaction entries only. */
  reaction?: string;
  reaction_id?: number;
};

export type ActivityFilter =
  | "all"
  | "dms"
  | "mentions"
  | "threads"
  | "reactions";

/** Per-row mark read/unread, or every unread entry of a tab. */
export async function markActivity(items: ActivityItem[], read: boolean) {
  await jsonPost("/ui/activity-mark", { items, read });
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
  await jsonPost("/api/conversations.mark", { channel, ts });
}

export async function markThread(channel: string, thread_ts: string) {
  await jsonPost("/ui/thread-mark", { channel, thread_ts });
}

export async function setThreadFollowing(
  channel: string,
  thread_ts: string,
  following: boolean,
): Promise<boolean> {
  const body = await jsonPost("/ui/thread-subscription", {
    channel,
    thread_ts,
    following,
  });
  return body.following === true;
}

export async function markThreadUnread(
  channel: string,
  thread_ts: string,
  ts: string,
) {
  await jsonPost("/ui/thread-unread", { channel, thread_ts, ts });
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

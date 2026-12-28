// Messages, forwards, links and files as the server sends them.
import { array, boolean, object, string } from "./values";
import { type RichBlocks, parseBlocks } from "../rich-text";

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
  /** A thread reply also sent to the channel (subtype thread_broadcast). */
  broadcast?: boolean;
  /** Thread roots only — whether the viewer follows the thread. */
  subscribed?: boolean;
  /** Thread roots — ts of the newest reply. */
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

export function messageLink(value: unknown): MessageLink {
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

export function chatFile(value: unknown): ChatFile {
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

export function message(value: unknown): Message {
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

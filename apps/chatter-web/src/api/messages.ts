// Messages: reading, editing and reacting.
import { jsonPost, request } from "./client";
import { type LiveMessage, type Message, message } from "./message-shapes";
import { array, boolean, object, string } from "./values";
import { type RichBlocks, sameBlocks } from "../rich-text";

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
  const body = await jsonPost("/api/chat.update", {
    channel,
    ts,
    ...(blocks?.length ? { blocks } : { text, blocks: [] }),
    ...(removeForward ? { attachments: [] } : {}),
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

export async function deleteMessage(
  channel: string,
  ts: string,
): Promise<void> {
  const body = await jsonPost("/api/chat.delete", { channel, ts });
  if (body.channel !== channel || body.ts !== ts)
    throw new Error("Unconfirmed message deletion response.");
}

export async function mutateReaction(
  channel: string,
  timestamp: string,
  name: string,
  remove: boolean,
): Promise<void> {
  await jsonPost(`/api/reactions.${remove ? "remove" : "add"}`, {
    channel,
    timestamp,
    name,
  });
}

/** Timestamp one microsecond before ts: the boundary that leaves ts unread. */
export function tsBefore(ts: string): string {
  const value = BigInt(ts.replace(".", "")) - 1n;
  return `${value / 1_000_000n}.${(value % 1_000_000n).toString().padStart(6, "0")}`;
}

// More actions › Copy link.
export async function getPermalink(
  channel: string,
  ts: string,
): Promise<string> {
  const params = new URLSearchParams({ channel, message_ts: ts });
  const body = await request(`/api/chat.getPermalink?${params}`);
  return string(body.permalink);
}

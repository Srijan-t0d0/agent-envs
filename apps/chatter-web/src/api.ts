export type Channel = {
  id: string;
  name: string;
  is_private: boolean;
  is_archived: boolean;
  is_member: boolean;
  num_members: number;
};
export type Reaction = { name: string; users: string[]; count: number };
export type Message = {
  user: string;
  text: string;
  ts: string;
  thread_ts?: string;
  reply_count?: number;
  reactions?: Reaction[];
};
export type User = {
  id: string;
  name: string;
  real_name: string;
  is_bot: boolean;
};
export type Workspace = {
  team: string;
  userId: string;
  users: User[];
  channels: Channel[];
  emojiNames: string[];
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
function boolean(value: unknown): boolean {
  if (typeof value !== "boolean")
    throw new Error("The server returned an invalid response.");
  return value;
}
export class ApiRejection extends Error {}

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
  if (body.ok === false)
    throw new ApiRejection(
      string(body.error).trim() || "The server returned an error.",
    );
  if (path.startsWith("/api/") && body.ok !== true)
    throw new Error("Invalid API response.");
  return body;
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
  return {
    reactions,
    user: string(row.user),
    text: string(row.text),
    ts,
    ...(row.thread_ts === undefined
      ? {}
      : { thread_ts: string(row.thread_ts) }),
    ...(row.reply_count === undefined
      ? {}
      : { reply_count: row.reply_count as number }),
  };
}
async function channels(signal: AbortSignal): Promise<Channel[]> {
  const rows: Channel[] = [];
  const seen = new Set<string>();
  let cursor = "";
  do {
    const query = new URLSearchParams({
      limit: "100",
      exclude_archived: "true",
      types: "public_channel,private_channel",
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
export async function loadWorkspace(signal: AbortSignal): Promise<Workspace> {
  const [listed, identity, bootstrap] = await Promise.all([
    channels(signal),
    request("/api/auth.test", { signal }),
    request("/ui/bootstrap", { signal }),
  ]);
  const userId = string(identity.user_id);
  if (bootstrap.current_user_id !== userId)
    throw new Error("Workspace identity mismatch.");
  return {
    team: string(identity.team),
    userId,
    emojiNames: array(bootstrap.emoji_names).map(string),
    channels: listed,
    users: array(bootstrap.users).map((value) => {
      const user = object(value);
      return {
        id: string(user.id),
        name: string(user.name),
        real_name: string(user.real_name),
        is_bot: boolean(user.is_bot),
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
  const body = await request(`/api/conversations.history?${query}`, { signal });
  return {
    messages: array(body.messages)
      .map(message)
      .filter((m) => !m.thread_ts || m.thread_ts === m.ts)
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
  const body = await request(`/api/conversations.replies?${query}`, { signal });
  return {
    messages: array(body.messages).map(message),
    nextCursor: string(object(body.response_metadata).next_cursor),
  };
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
export async function postMessage(
  channel: string,
  text: string,
  threadTs?: string,
): Promise<Message> {
  const body = await request("/api/chat.postMessage", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      channel,
      text,
      ...(threadTs ? { thread_ts: threadTs } : {}),
    }),
  });
  const posted = message(body.message);
  if (
    body.channel !== channel ||
    body.ts !== posted.ts ||
    (threadTs && posted.thread_ts !== threadTs)
  )
    throw new Error("Unconfirmed message response.");
  return posted;
}

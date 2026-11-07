export type Channel = {
  id: string;
  name: string;
  is_private: boolean;
  is_archived: boolean;
  is_member: boolean;
  num_members: number;
  is_im?: boolean;
  is_mpim?: boolean;
  group_display_name?: string;
  members?: string[];
  topic?: { value: string };
  purpose?: { value: string };
};
export type Reaction = { name: string; users: string[]; count: number };
export type LiveMessage = {
  deleted?: false;
  user: string;
  text: string;
  ts: string;
  thread_ts?: string;
  reply_count?: number;
  reactions?: Reaction[];
  edited?: { user: string; ts: string };
} & (
  | { subtype?: undefined }
  | { subtype: "group_name"; old_name: string; name: string }
  | { subtype: "channel_name"; old_name: string; name: string }
  | { subtype: "group_topic"; topic: string }
  | { subtype: "channel_topic"; topic: string }
  | { subtype: "channel_purpose"; purpose: string }
);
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
  };
};
export type BootstrapUser = User & { display_name: string };
export type Workspace = {
  team: string;
  userId: string;
  worldTime: number;
  users: BootstrapUser[];
  channels: Channel[];
  emojiNames: string[];
  recentChannels: string[];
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
  if (body.ok === false) {
    const error = string(body.error).trim() || "The server returned an error.";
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
    row.subtype !== "group_name" &&
    row.subtype !== "group_topic" &&
    row.subtype !== "channel_name" &&
    row.subtype !== "channel_topic" &&
    row.subtype !== "channel_purpose"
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
          : {}),
    user: string(row.user),
    text: string(row.text),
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
): Promise<LiveMessage> {
  const body = await request("/api/chat.update", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ channel, ts, text }),
  });
  const updated = message(body.message);
  if (
    updated.deleted ||
    body.channel !== channel ||
    body.ts !== ts ||
    updated.ts !== ts ||
    body.text !== text ||
    updated.text !== text
  )
    throw new Error("Unconfirmed message update response.");
  return updated;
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
): Promise<LiveMessage> {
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
    posted.deleted ||
    body.channel !== channel ||
    body.ts !== posted.ts ||
    (threadTs && posted.thread_ts !== threadTs)
  )
    throw new Error("Unconfirmed message response.");
  return posted;
}

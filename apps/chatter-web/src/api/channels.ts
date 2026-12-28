// Channels and direct messages: lists, changes and per-conversation preferences.
import { jsonPost, request, tolerate } from "./client";
import { array, boolean, object, string } from "./values";

export type Channel = {
  id: string;
  name: string;
  is_private: boolean;
  is_archived: boolean;
  is_member: boolean;
  num_members: number;
  created?: number;
  /** Creator id for the channel intro. */
  creator?: string;
  is_im?: boolean;
  is_mpim?: boolean;
  group_display_name?: string;
  members?: string[];
  topic?: { value: string };
  purpose?: { value: string };
};

export async function channels(signal: AbortSignal): Promise<Channel[]> {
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
  // Slack's admin-only channel actions live on /ui routes.
  if (method === "delete" || method === "convertToPrivate") {
    await jsonPost(
      method === "delete"
        ? "/ui/channel-delete"
        : "/ui/channel-convert-private",
      { channel: args.channel },
    );
    return undefined;
  }
  const body = await jsonPost(`/api/conversations.${method}`, args);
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
  const body = await jsonPost("/ui/replace-private-channel", {
    channel,
    users,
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
  const body = await jsonPost("/api/conversations.open", {
    users: users.join(","),
    prevent_creation: preventCreation,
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
  const body = await jsonPost("/ui/group-name", {
    channel,
    name,
    only_if_empty: onlyIfEmpty,
    expected_name: expectedName,
  });
  if (body.ok !== true || body.channel !== channel || body.name !== name.trim())
    throw new Error("Unconfirmed group name response.");
}

// Sidebar state (closed DMs). Returns the DMs currently hidden.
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
  const body = await jsonPost("/ui/sidebar", { channel, closed });
  return array(body.closed).map(string);
}

// Conversation stars (stars.add with only `channel`) and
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
  // Temporary mute end (seconds) and Advanced settings flags.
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

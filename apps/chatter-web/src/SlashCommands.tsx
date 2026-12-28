import { formatDateTime } from "./identity-display";
// Slack-style built-in slash commands for the message composer (batch 5, E6).
// Every command is wired to an existing backend method; nothing here invents
// server state.
import {
  addReminder,
  endSnooze,
  loadDetails,
  loadReminders,
  manageChannel,
  openDm,
  saveChannelPrefs,
  postMessage,
  setOwnPresence,
  setOwnProfile,
  setSnooze,
  type BootstrapUser,
  type Channel,
  type User,
} from "./api";
import type { RichBlocks, RichInline } from "./rich-text";

export type SlashCommand = {
  name: string;
  usage: string;
  description: string;
  unavailable?: boolean;
};

/** The composer "/" menu, alphabetical as in Slack. */
export const SLASH_COMMANDS: SlashCommand[] = [
  { name: "active", usage: "", description: "Mark yourself as active" },
  { name: "archive", usage: "", description: "Archive the current channel" },
  { name: "away", usage: "", description: "Toggle your away status" },
  {
    name: "collapse",
    usage: "",
    description: "Collapse all inline images and files in the current channel",
  },
  {
    name: "dm",
    usage: "@user [your message]",
    description: "Send a direct message to someone",
  },
  {
    name: "dnd",
    usage: "[some description of time]",
    description: "Starts or ends a Do Not Disturb session",
  },
  {
    name: "expand",
    usage: "",
    description: "Expand all inline images and files in the current channel",
  },
  {
    name: "feed",
    usage: "help [or subscribe, list, remove...]",
    description: "Manage RSS subscriptions",
    unavailable: true,
  },
  {
    name: "invite",
    usage: "@user [#channel]",
    description: "Invite someone to this channel",
  },
  { name: "join", usage: "#channel", description: "Join a channel" },
  { name: "leave", usage: "", description: "Leave the current channel" },
  { name: "me", usage: "your message", description: "Display action text" },
  {
    name: "msg",
    usage: "@user [your message]",
    description: "Send a direct message to someone",
  },
  { name: "open", usage: "#channel", description: "Open a channel" },
  { name: "remind", usage: "me [what] [when]", description: "Set a reminder" },
  {
    name: "remove",
    usage: "@user",
    description: "Remove someone from the current channel",
  },
  {
    name: "search",
    usage: "[your query]",
    description: "Search messages and files",
  },
  {
    name: "shrug",
    usage: "[your message]",
    description: "Appends ¯\\_(ツ)_/¯ to your message",
  },
  {
    name: "status",
    usage: "[clear] or [:emoji:] [your status]",
    description: "Set or clear your custom status",
  },
  { name: "topic", usage: "[text]", description: "Set the channel topic" },
  {
    name: "who",
    usage: "",
    description: "List members of the current channel",
  },
];

/** B6 (CO2): built-in shortcut rows listed after the "/" commands, as in Slack. */
export type SlashShortcut = {
  id: string;
  label: string;
  channelOnly?: boolean;
};
export const SLASH_SHORTCUTS: SlashShortcut[] = [
  { id: "browse", label: "Browse channels" },
  { id: "create", label: "Create a channel" },
  { id: "snippet", label: "Create a text snippet" },
  {
    id: "description",
    label: "Edit this channel's description",
    channelOnly: true,
  },
  { id: "invite", label: "Invite someone to this channel", channelOnly: true },
  { id: "leave", label: "Leave this channel", channelOnly: true },
  { id: "mute", label: "Mute this channel", channelOnly: true },
  { id: "pause", label: "Pause all your notifications" },
  { id: "search", label: "Search — for anything, anywhere in Chatter" },
];
/** Shortcut rows matching the text typed after "/". */
export function slashShortcuts(
  query: string,
  channel: Channel,
): SlashShortcut[] {
  const q = query.toLowerCase();
  return SLASH_SHORTCUTS.filter(
    (s) =>
      (!s.channelOnly || isChannel(channel)) &&
      s.label.toLowerCase().includes(q),
  );
}
/**
 * Runs a shortcut row. Dialog-opening rows are handed to App (or the
 * composer's Attach control) as "chatter:shortcut" events.
 */
export async function runShortcut(
  id: string,
  channel: Channel,
  editorRoot: HTMLElement | null,
): Promise<Exclude<SlashOutcome, { kind: "send" }>> {
  try {
    switch (id) {
      case "snippet":
        editorRoot?.dispatchEvent(
          new CustomEvent("chatter:attach", { detail: "snippet" }),
        );
        return { kind: "done", notice: "" };
      case "search":
        window.setTimeout(() =>
          document
            .querySelector<HTMLElement>(
              ".topbar [role=combobox], .topbar input",
            )
            ?.focus(),
        );
        return { kind: "done", notice: "" };
      case "leave":
        await manageChannel("leave", { channel: channel.id });
        return { kind: "done", notice: `You left ${channelLabel(channel)}.` };
      case "mute": {
        const prefs = await saveChannelPrefs(channel.id, { muted: true });
        window.dispatchEvent(
          new CustomEvent("chatter:channel-prefs-changed", { detail: prefs }),
        );
        return { kind: "done", notice: `${channelLabel(channel)} is muted.` };
      }
      case "pause":
        await setSnooze(60);
        workspaceChanged();
        return { kind: "done", notice: "Notifications are paused for 1 hour." };
      default:
        window.dispatchEvent(
          new CustomEvent("chatter:shortcut", {
            detail: { id, channel: channel.id },
          }),
        );
        return { kind: "done", notice: "" };
    }
  } catch (error) {
    return { kind: "error", notice: reason(error) };
  }
}

export type SlashContext = {
  channel: Channel;
  currentUserId?: string;
  users: User[];
  channels: Channel[];
};

/** What the composer should do after a command ran. */
export type SlashOutcome =
  | { kind: "done"; notice: string }
  | { kind: "error"; notice: string }
  | { kind: "send"; html: string };

const esc = (s: string) =>
  s
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");

/** Command source text: rich mentions become <@U…>/<#C…> so arguments resolve by id. */
export function commandSource(text: string, blocks: RichBlocks | null): string {
  if (!blocks?.length) return text;
  const inline = (items: RichInline[]) =>
    items
      .map((i) =>
        i.type === "text"
          ? i.text
          : i.type === "user"
            ? `<@${i.user_id}>`
            : i.type === "channel"
              ? `<#${i.channel_id}>`
              : i.type === "emoji"
                ? `:${i.name}:`
                : i.type === "broadcast"
                  ? `<!${i.range}>`
                  : i.text || i.url,
      )
      .join("");
  const lines: string[] = [];
  for (const block of blocks) {
    if (block.type !== "rich_text") continue;
    for (const element of block.elements)
      if (element.type === "rich_text_list")
        lines.push(...element.elements.map((s) => inline(s.elements)));
      else lines.push(inline(element.elements));
  }
  return lines.join("\n");
}

/** Parses "/name rest"; null when the text is not command-shaped (e.g. "/tmp/x"). */
export function parseSlash(
  source: string,
): { name: string; rest: string } | null {
  const match = /^\/([a-z][a-z0-9_-]*)(?:\s+([\s\S]*))?$/i.exec(source.trim());
  return match
    ? { name: match[1].toLowerCase(), rest: (match[2] ?? "").trim() }
    : null;
}

function navigate(set: Record<string, string>) {
  const url = new URL(window.location.href);
  for (const key of ["view", "q", "tab", "compose", "thread", "message"])
    url.searchParams.delete(key);
  for (const [key, value] of Object.entries(set))
    url.searchParams.set(key, value);
  window.history.pushState(null, "", url);
  window.dispatchEvent(new PopStateEvent("popstate"));
}
/** Asks App to reload identity (status, presence, DND) after a change. */
function workspaceChanged() {
  window.dispatchEvent(new Event("chatter:workspace-changed"));
}
function userLabel(users: User[], id: string) {
  const u = users.find((x) => x.id === id) as
    | (User & { display_name?: string })
    | undefined;
  return (
    "@" +
    (u?.display_name ||
      u?.profile?.display_name ||
      u?.real_name ||
      u?.name ||
      id)
  );
}
function findUser(users: User[], token: string): User | undefined {
  const id = /^<@([A-Z0-9]+)>$/i.exec(token)?.[1];
  if (id) return users.find((u) => u.id === id);
  const name = token.replace(/^@/, "").toLowerCase();
  if (!name) return undefined;
  return users.find((u) => {
    const d =
      (u as User & { display_name?: string }).display_name ||
      u.profile?.display_name ||
      "";
    return (
      !u.deleted &&
      [u.name, u.real_name, d].some((n) => n && n.toLowerCase() === name)
    );
  });
}
function findChannel(channels: Channel[], token: string): Channel | undefined {
  const id = /^<#([A-Z0-9]+)>$/i.exec(token)?.[1];
  if (id) return channels.find((c) => c.id === id);
  const name = token.replace(/^#/, "").toLowerCase();
  return channels.find(
    (c) => !c.is_im && !c.is_mpim && c.name.toLowerCase() === name,
  );
}
const channelLabel = (c: Channel) =>
  c.is_im || c.is_mpim ? "this conversation" : `#${c.name}`;
const isChannel = (c: Channel) => !c.is_im && !c.is_mpim;
function reason(error: unknown) {
  const text = error instanceof Error ? error.message : String(error);
  return text || "Something went wrong.";
}

// "/remind me to X in 10 minutes" → { what, when } in a form reminders.add parses.
const WHEN = [
  /\s+(in (?:a|an|\d+) (?:sec|second|min|minute|hr|hour|day|week)s?)$/i,
  /\s+((?:tomorrow )?at \d{1,2}(?::\d{2})? ?(?:am|pm)?(?: tomorrow)?)$/i,
  /\s+(tomorrow)$/i,
];
const WHEN_FIRST = [
  /^(in (?:a|an|\d+) (?:sec|second|min|minute|hr|hour|day|week)s?)\s+/i,
  /^((?:tomorrow )?at \d{1,2}(?::\d{2})? ?(?:am|pm)?(?: tomorrow)?)\s+/i,
  /^(tomorrow)\s+/i,
];
export function parseRemind(
  rest: string,
): { who: string; what: string; when: string } | null {
  const who = /^(\S+)\s+/.exec(rest)?.[1];
  if (!who) return null;
  let body = rest.slice(who.length).trim();
  let when = "";
  for (const pattern of WHEN) {
    const m = pattern.exec(" " + body);
    if (m) {
      when = m[1];
      body = (" " + body).slice(0, m.index).trim();
      break;
    }
  }
  if (!when)
    for (const pattern of WHEN_FIRST) {
      const m = pattern.exec(body);
      if (m) {
        when = m[1];
        body = body.slice(m[0].length).trim();
        break;
      }
    }
  const what = body
    .replace(/^to\s+/i, "")
    .replace(/^"(.*)"$/, "$1")
    .trim();
  if (!when || !what) return null;
  return { who, what, when: when.toLowerCase() };
}
function formatAt(epoch: number, _tzOffset?: number) {
  return formatDateTime(new Date(epoch * 1000), {
    weekday: "long",
    month: "long",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}
const DND_UNITS: Record<string, number> = {
  m: 1,
  min: 1,
  mins: 1,
  minute: 1,
  minutes: 1,
  h: 60,
  hr: 60,
  hrs: 60,
  hour: 60,
  hours: 60,
  d: 1440,
  day: 1440,
  days: 1440,
};
export function parseDnd(rest: string): number | "off" | null {
  const text = rest
    .trim()
    .toLowerCase()
    .replace(/^for\s+/, "");
  if (!text) return 60;
  if (["off", "end", "stop"].includes(text)) return "off";
  const m = /^(a|an|\d+)\s*([a-z]+)$/.exec(text);
  if (!m || !DND_UNITS[m[2]]) return null;
  const amount = m[1] === "a" || m[1] === "an" ? 1 : Number(m[1]);
  return amount > 0 ? amount * DND_UNITS[m[2]] : null;
}

const usage = (name: string) => {
  const c = SLASH_COMMANDS.find((x) => x.name === name);
  return `Usage: /${name}${c?.usage ? ` ${c.usage}` : ""}`;
};

/**
 * Runs a slash command. Returns null when the text is not a command, so the
 * composer sends it as a normal message.
 */
export async function runSlash(
  source: string,
  ctx: SlashContext,
): Promise<SlashOutcome | null> {
  const parsed = parseSlash(source);
  if (!parsed) return null;
  const { name, rest } = parsed;
  const { channel, users, channels, currentUserId } = ctx;
  const me = users.find((u) => u.id === currentUserId) as
    | BootstrapUser
    | undefined;
  const command = SLASH_COMMANDS.find((c) => c.name === name);
  if (!command)
    return {
      kind: "error",
      notice: `/${name} is not a valid command. In Chatter, all messages that start with the "/" character are interpreted as commands.`,
    };
  if (command.unavailable)
    return { kind: "error", notice: `/${name} is not available in Chatter.` };
  try {
    switch (name) {
      case "shrug":
        return {
          kind: "send",
          html: `<p>${esc(rest ? `${rest} ` : "")}¯\\_(ツ)_/¯</p>`,
        };
      case "me":
        if (!rest) return { kind: "error", notice: usage(name) };
        return { kind: "send", html: `<p><em>${esc(rest)}</em></p>` };
      case "active":
        await setOwnPresence("auto");
        workspaceChanged();
        return { kind: "done", notice: "You are now marked as active." };
      case "away": {
        const away = me?.presence !== "away";
        await setOwnPresence(away ? "away" : "auto");
        workspaceChanged();
        return {
          kind: "done",
          notice: away
            ? "You are now marked as away."
            : "You are now marked as active.",
        };
      }
      case "dnd": {
        const minutes = parseDnd(rest);
        if (minutes === null)
          return {
            kind: "error",
            notice: `${usage(name)} (for example "/dnd 30 minutes" or "/dnd off")`,
          };
        if (minutes === "off") {
          await endSnooze();
          workspaceChanged();
          return {
            kind: "done",
            notice:
              "Do Not Disturb is off. You'll receive notifications again.",
          };
        }
        await setSnooze(minutes);
        workspaceChanged();
        return {
          kind: "done",
          notice: `Do Not Disturb is on for ${minutes % 60 === 0 ? `${minutes / 60} hour${minutes === 60 ? "" : "s"}` : `${minutes} minute${minutes === 1 ? "" : "s"}`}. Notifications are paused.`,
        };
      }
      case "status": {
        if (!rest) return { kind: "error", notice: usage(name) };
        if (rest.toLowerCase() === "clear") {
          await setOwnProfile({
            status_text: "",
            status_emoji: "",
            status_expiration: 0,
          });
          workspaceChanged();
          return { kind: "done", notice: "Your status has been cleared." };
        }
        const emoji = /^(:[a-z0-9_+'-]+:)\s*/i.exec(rest);
        const text = emoji ? rest.slice(emoji[0].length).trim() : rest;
        await setOwnProfile({
          status_text: text,
          status_emoji: emoji ? emoji[1] : ":speech_balloon:",
          status_expiration: 0,
        });
        workspaceChanged();
        return {
          kind: "done",
          notice: `Your status is now: ${emoji ? `${emoji[1]} ` : ""}${text}`,
        };
      }
      case "remind": {
        if (rest.toLowerCase() === "list") {
          const open = (await loadReminders()).filter((r) => !r.complete_ts);
          return {
            kind: "done",
            notice: open.length
              ? `Your reminders: ${open.map((r) => `“${r.text}” at ${formatAt(r.time, me?.tz_offset ?? 0)}`).join("; ")}`
              : "You have no upcoming reminders.",
          };
        }
        const reminder = parseRemind(rest);
        if (!reminder)
          return {
            kind: "error",
            notice: `${usage(name)} (for example "/remind me to stretch in 10 minutes")`,
          };
        if (
          reminder.who.toLowerCase() !== "me" &&
          findUser(users, reminder.who)?.id !== currentUserId
        )
          return {
            kind: "error",
            notice:
              "In Chatter you can only set reminders for yourself. Try /remind me …",
          };
        const created = await addReminder(reminder.what, reminder.when);
        return {
          kind: "done",
          notice: `Got it! I'll remind you “${created.text}” on ${formatAt(created.time, me?.tz_offset ?? 0)}.`,
        };
      }
      case "collapse":
      case "expand":
        document.documentElement.dataset.mediaCollapsed = String(
          name === "collapse",
        );
        return {
          kind: "done",
          notice:
            name === "collapse"
              ? "Inline images and files are collapsed."
              : "Inline images and files are expanded.",
        };
      case "search":
        if (!rest) return { kind: "error", notice: usage(name) };
        navigate({ view: "search", q: rest });
        return { kind: "done", notice: "" };
      case "open":
      case "join": {
        const target = rest
          ? findChannel(channels, rest.split(/\s+/)[0])
          : undefined;
        if (!target)
          return {
            kind: "error",
            notice: rest
              ? `Couldn't find a channel named ${rest.split(/\s+/)[0]}.`
              : usage(name),
          };
        if (name === "join" && !target.is_member)
          await manageChannel("join", { channel: target.id });
        navigate({ channel: target.id });
        return { kind: "done", notice: "" };
      }
      case "msg":
      case "dm": {
        const [token, ...words] = rest.split(/\s+/);
        const target = token ? findUser(users, token) : undefined;
        if (!target)
          return {
            kind: "error",
            notice: token
              ? `Couldn't find a person named ${token}.`
              : usage(name),
          };
        const dm = await openDm([target.id]);
        const message = words.join(" ").trim();
        if (!message) {
          navigate({ channel: dm });
          return { kind: "done", notice: "" };
        }
        await postMessage(dm, message);
        return {
          kind: "done",
          notice: `Sent to ${userLabel(users, target.id)}: ${message}`,
        };
      }
      case "who": {
        const ids = channel.members?.length
          ? channel.members
          : (await loadDetails(channel.id, new AbortController().signal))
              .members;
        return {
          kind: "done",
          notice: `Members of ${channelLabel(channel)} (${ids.length}): ${ids.map((id) => userLabel(users, id)).join(", ")}`,
        };
      }
      case "topic":
        if (!isChannel(channel))
          return { kind: "error", notice: "/topic only works in channels." };
        await manageChannel("setTopic", { channel: channel.id, topic: rest });
        return {
          kind: "done",
          notice: rest
            ? `You set the channel topic: ${rest}`
            : "You cleared the channel topic.",
        };
      case "leave":
        if (!isChannel(channel))
          return { kind: "error", notice: "/leave only works in channels." };
        await manageChannel("leave", { channel: channel.id });
        return { kind: "done", notice: `You left ${channelLabel(channel)}.` };
      case "archive":
        if (!isChannel(channel))
          return { kind: "error", notice: "/archive only works in channels." };
        await manageChannel("archive", { channel: channel.id });
        return {
          kind: "done",
          notice: `You archived ${channelLabel(channel)}.`,
        };
      case "invite":
      case "remove": {
        const tokens = rest.split(/\s+/).filter(Boolean);
        const people = tokens
          .filter((t) => !t.startsWith("#") && !t.startsWith("<#"))
          .map((t) => findUser(users, t));
        const targetToken =
          name === "invite"
            ? tokens.find((t) => t.startsWith("#") || t.startsWith("<#"))
            : undefined;
        const target = targetToken
          ? findChannel(channels, targetToken)
          : channel;
        if (!people.length || people.some((p) => !p) || !target)
          return { kind: "error", notice: usage(name) };
        if (!isChannel(target))
          return { kind: "error", notice: `/${name} only works in channels.` };
        const ids = people.map((p) => p!.id);
        if (name === "invite")
          await manageChannel("invite", {
            channel: target.id,
            users: ids.join(","),
          });
        else
          for (const id of ids)
            await manageChannel("kick", { channel: target.id, user: id });
        const who = ids.map((id) => userLabel(users, id)).join(", ");
        return {
          kind: "done",
          notice:
            name === "invite"
              ? `Added ${who} to ${channelLabel(target)}.`
              : `Removed ${who} from ${channelLabel(target)}.`,
        };
      }
    }
  } catch (error) {
    return { kind: "error", notice: `/${name} failed: ${reason(error)}` };
  }
  return null;
}

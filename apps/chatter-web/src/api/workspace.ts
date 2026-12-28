// Everything the app loads first.
import {
  type Channel,
  type ChannelNotificationLevel,
  channels,
} from "./channels";
import { request } from "./client";
import {
  type BootstrapUser,
  type Preferences,
  defaultPreferences,
} from "./people";
import { array, boolean, object, string } from "./values";

export type Workspace = {
  team: string;
  userId: string;
  worldTime: number;
  users: BootstrapUser[];
  channels: Channel[];
  emojiNames: string[];
  recentChannels: string[];
  preferences: Preferences;
  /** Conversation stars and notification prefs (bootstrap). */
  starredChannels?: string[];
  mutedChannels?: string[];
  channelNotifications?: Record<string, ChannelNotificationLevel>;
};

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

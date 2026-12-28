// People: profiles, presence and the signed-in user's preferences.
import { jsonPost, request, tolerate } from "./client";
import { array, boolean, object, string } from "./values";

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
  // Notifications, Availability, Home, Language & region, Advanced.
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

export function user(value: unknown): User {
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

// Invite People to the workspace; each address becomes a pending member.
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

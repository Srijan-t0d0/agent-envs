// V7 lean: the signed-in user's preferences plus shared name/time/status helpers.
// App owns the preference state and calls applyPreferences before rendering,
// so plain render-time reads here always see the current values.
import { defaultPreferences, type Preferences, type User } from "./api";
import { emojiGlyph } from "./emoji";

let current: Preferences = defaultPreferences;

export function applyPreferences(preferences: Preferences) {
  current = preferences;
  // Color Mode "System" follows the OS setting.
  document.documentElement.dataset.theme =
    preferences.theme === "system"
      ? window.matchMedia?.("(prefers-color-scheme: light)").matches
        ? "light"
        : "dark"
      : preferences.theme;
}
export function preferences() {
  return current;
}

// Batch 7: components outside the Preferences dialog (the VIP toggle on a
// profile) save preferences too; App registers the sink that stores them.
let sink: ((preferences: Preferences) => void) | undefined;
export function setPreferencesSink(
  next: ((preferences: Preferences) => void) | undefined,
) {
  sink = next;
}
export function preferencesSaved(preferences: Preferences) {
  applyPreferences(preferences);
  sink?.(preferences);
}

type Person = User & {
  display_name?: string;
  status_emoji?: string;
  status_text?: string;
};

/** The author label used in messages, per the "display name vs full name" preference. */
export function personName(user: Person | undefined): string | undefined {
  if (!user) return undefined;
  const display = user.display_name || user.profile?.display_name;
  if (current.name_display === "display_name" && display) return display;
  return user.real_name || user.name;
}

// One formatter for every user-visible time: the user's time-zone preference
// (Preferences › Language & region, users.info tz) and 12h/24h clock.
function zone(): string | undefined {
  return current.timezone || undefined;
}
export function formatDateTime(
  date: Date,
  options: Intl.DateTimeFormatOptions,
  timeZone = zone(),
): string {
  try {
    return new Intl.DateTimeFormat("en-US", {
      ...(options.hour
        ? { hourCycle: current.time_format === "24h" ? "h23" : "h12" }
        : {}),
      ...options,
      ...(timeZone ? { timeZone } : {}),
    }).format(date);
  } catch {
    return new Intl.DateTimeFormat("en-US", options).format(date);
  }
}
export function formatClock(date: Date, timeZone = zone()): string {
  return formatDateTime(date, { hour: "numeric", minute: "2-digit" }, timeZone);
}
/** "Oct 31, 5:00 PM" in the user's zone. */
export function formatShortDateTime(date: Date): string {
  return formatDateTime(date, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}
/** Calendar day key (YYYY-MM-DD) in the user's zone, for same-day comparisons. */
export function dayKey(date: Date): string {
  return formatDateTime(date, {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).replace(/(\d+)\/(\d+)\/(\d+)/, "$3-$1-$2");
}

export const emojiGlyphs: Record<string, string> = {
  speech_balloon: "💬",
  calendar: "📅",
  spiral_calendar_pad: "🗓️",
  car: "🚗",
  face_with_thermometer: "🤒",
  palm_tree: "🌴",
  house_with_garden: "🏡",
  headphones: "🎧",
  coffee: "☕",
  eyes: "👀",
  heart: "❤️",
  joy: "😂",
  pray: "🙏",
  raised_hands: "🙌",
  rocket: "🚀",
  tada: "🎉",
  thumbsup: "👍",
  wave: "👋",
  white_check_mark: "✅",
};

/** ":calendar:" -> "📅"; unknown names fall back to the shortcode. */
export function statusGlyph(emoji: string | undefined): string {
  if (!emoji) return "";
  const name = emoji.replace(/^:|:$/g, "");
  return emojiGlyphs[name] ?? emojiGlyph(name) ?? emoji;
}

export function statusOf(
  user: Person | undefined,
): { emoji: string; text: string } | undefined {
  const emoji = user?.status_emoji ?? user?.profile?.status_emoji;
  const text = user?.status_text ?? user?.profile?.status_text;
  return emoji || text
    ? { emoji: statusGlyph(emoji), text: text ?? "" }
    : undefined;
}

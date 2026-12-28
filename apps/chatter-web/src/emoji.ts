// Slack's standard emoji set (Unicode 15) from @emoji-mart/data, whose ids and
// aliases are the emoji-datasource short names Slack uses (:+1:, :man-raising-hand:,
// :flag-in:, ...). Skin tones follow Slack's "name::skin-tone-N" (N = 2..6).
import emojiData from "@emoji-mart/data/sets/15/native.json";

export type EmojiSkin = { native: string; unified: string };
export type EmojiEntry = {
  id: string;
  name: string;
  keywords?: string[];
  skins: EmojiSkin[];
};
const data = emojiData as unknown as {
  categories: { id: string; emojis: string[] }[];
  emojis: Record<string, EmojiEntry>;
  aliases: Record<string, string>;
};
export const EMOJI_CATEGORIES: {
  id: string;
  label: string;
  emojis: string[];
}[] = data.categories.map((c) => ({
  id: c.id,
  label:
    {
      people: "Smileys & People",
      nature: "Animals & Nature",
      foods: "Food & Drink",
      activity: "Activities",
      places: "Travel & Places",
      objects: "Objects",
      symbols: "Symbols",
      flags: "Flags",
    }[c.id] ?? c.id,
  emojis: c.emojis,
}));
const aliasesOf: Record<string, string[]> = {};
for (const [alias, id] of Object.entries(data.aliases))
  (aliasesOf[id] ??= []).push(alias);
const allEntries = Object.values(data.emojis);

export function emojiEntry(id: string): EmojiEntry | undefined {
  return data.emojis[id] ?? data.emojis[data.aliases[id] ?? ""];
}
/** Resolve a Slack name such as "wave", "thumbsup" or "wave::skin-tone-3". */
export function resolveEmoji(
  name: string,
): { entry: EmojiEntry; tone: number } | undefined {
  const match = /^(.+?)(?:::skin-tone-([2-6]))?$/.exec(name);
  if (!match) return undefined;
  const entry = emojiEntry(match[1]);
  if (!entry) return undefined;
  const tone = match[2] ? Number(match[2]) : 1;
  if (tone > 1 && entry.skins.length < 6) return undefined;
  return { entry, tone };
}
export function emojiSkin(entry: EmojiEntry, tone = 1): EmojiSkin {
  return entry.skins[tone - 1] ?? entry.skins[0];
}
export function emojiGlyph(name: string): string | undefined {
  const found = resolveEmoji(name);
  return found ? emojiSkin(found.entry, found.tone).native : undefined;
}
/** Slack reaction/shortcode name for an emoji at a skin tone. */
export function emojiName(entry: EmojiEntry, tone = 1): string {
  return tone > 1 && entry.skins.length >= 6
    ? `${entry.id}::skin-tone-${tone}`
    : entry.id;
}
export function emojiAliases(entry: EmojiEntry): string[] {
  return aliasesOf[entry.id] ?? [];
}
/** Prefix matches on a short name first, then substring/name/keyword matches. */
export function searchEmoji(query: string, limit = Infinity): EmojiEntry[] {
  const q = query.trim().toLowerCase().replace(/^:|:$/g, "");
  if (!q) return [];
  const names = (e: EmojiEntry) => [e.id, ...(aliasesOf[e.id] ?? [])];
  const prefix = allEntries.filter((e) =>
    names(e).some((n) => n.startsWith(q)),
  );
  const seen = new Set(prefix);
  const rest = allEntries.filter(
    (e) =>
      !seen.has(e) &&
      (names(e).some((n) => n.includes(q)) ||
        e.name.toLowerCase().includes(q) ||
        (e.keywords ?? []).some((k) => k.includes(q))),
  );
  return [...prefix, ...rest].slice(0, limit);
}
/** Replace known :shortcodes: (with optional ::skin-tone-N) with glyphs. */
export function emojify(text: string): string {
  if (!text.includes(":")) return text;
  return text.replace(
    /:([a-z0-9_+\-]+(?:::skin-tone-[2-6])?):/g,
    (whole, name: string) => emojiGlyph(name) ?? whole,
  );
}

const RECENT_KEY = "chatter.emoji.recent";
const TONE_KEY = "chatter.emoji.skinTone";
export function recentEmoji(): string[] {
  try {
    const value = JSON.parse(localStorage.getItem(RECENT_KEY) ?? "[]");
    return Array.isArray(value)
      ? value.filter(
          (id): id is string => typeof id === "string" && !!emojiEntry(id),
        )
      : [];
  } catch {
    return [];
  }
}
export function recordRecentEmoji(id: string) {
  try {
    const next = [id, ...recentEmoji().filter((item) => item !== id)].slice(
      0,
      36,
    );
    localStorage.setItem(RECENT_KEY, JSON.stringify(next));
  } catch {
    // Storage is optional.
  }
}
export function preferredSkinTone(): number {
  try {
    const tone = Number(localStorage.getItem(TONE_KEY) ?? 1);
    return tone >= 1 && tone <= 6 ? tone : 1;
  } catch {
    return 1;
  }
}
export function setPreferredSkinTone(tone: number) {
  try {
    localStorage.setItem(TONE_KEY, String(tone));
  } catch {
    // Storage is optional.
  }
}

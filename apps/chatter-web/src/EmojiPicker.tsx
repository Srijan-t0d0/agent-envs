import { useMemo, useState, type Ref } from "react";
import {
  EMOJI_CATEGORIES,
  emojiAliases,
  emojiEntry,
  emojiName,
  emojiSkin,
  preferredSkinTone,
  recentEmoji,
  recordRecentEmoji,
  searchEmoji,
  setPreferredSkinTone,
  type EmojiEntry,
} from "./emoji";
import "./emoji.css";

const TONES = ["✋", "✋🏻", "✋🏼", "✋🏽", "✋🏾", "✋🏿"];
const TONE_LABELS = [
  "Default",
  "Light",
  "Medium-light",
  "Medium",
  "Medium-dark",
  "Dark",
];

/**
 * Slack-style emoji picker: search, recently used, categories and a skin-tone
 * choice. `allowed` restricts choices to a registry (reactions); `custom` adds
 * registry names that have no standard glyph.
 */
export function EmojiPicker({
  onPick,
  allowed,
  custom = [],
  searchRef,
  label = "Search emoji",
}: {
  onPick(choice: {
    entry?: EmojiEntry;
    name: string;
    native: string;
    unified?: string;
  }): void;
  allowed?: Set<string>;
  custom?: string[];
  searchRef?: Ref<HTMLInputElement>;
  label?: string;
}) {
  const [query, setQuery] = useState("");
  const [highlight, setHighlight] = useState(0);
  const [tone, setTone] = useState(preferredSkinTone);
  const [toneOpen, setToneOpen] = useState(false);
  const recent = useMemo(() => recentEmoji(), []);
  const [category, setCategory] = useState(recent.length ? "recent" : "people");
  // A registry may list an alias (thumbsup) rather than the canonical id (+1).
  const registered = (entry: EmojiEntry) =>
    [entry.id, ...emojiAliases(entry)].find((name) => allowed?.has(name));
  const permitted = (entry: EmojiEntry) => !allowed || !!registered(entry);
  const tabs = [
    ...(recent.length ? [{ id: "recent", label: "Recently used" }] : []),
    ...EMOJI_CATEGORIES,
    ...(custom.length ? [{ id: "custom", label: "Custom" }] : []),
  ];
  const ids =
    category === "recent"
      ? recent
      : (EMOJI_CATEGORIES.find((c) => c.id === category)?.emojis ?? []);
  const entries = (
    query ? searchEmoji(query) : ids.map((id) => emojiEntry(id))
  ).filter((e): e is EmojiEntry => !!e && permitted(e));
  const customMatches = custom.filter((name) =>
    query ? name.includes(query.toLowerCase()) : category === "custom",
  );
  function choose(entry: EmojiEntry) {
    const skinTone = entry.skins.length >= 6 ? tone : 1;
    let name = emojiName(entry, skinTone);
    if (allowed && !allowed.has(name)) name = registered(entry) ?? entry.id;
    const skin = emojiSkin(entry, name.includes("::skin-tone-") ? skinTone : 1);
    recordRecentEmoji(entry.id);
    onPick({
      entry,
      name,
      native: skin.native,
      unified: skin.unified.toLowerCase(),
    });
  }
  return (
    <div className="emoji-picker">
      <div className="emoji-picker-top">
        <input
          ref={searchRef}
          autoFocus
          aria-label={label}
          placeholder="Search all emoji"
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setHighlight(0);
          }}
          onKeyDown={(event) => {
            const total = entries.length + customMatches.length;
            if (!query || !total) return;
            if (event.key === "Enter") {
              event.preventDefault();
              const index = Math.min(highlight, total - 1);
              if (index < entries.length) choose(entries[index]);
              else {
                const name = customMatches[index - entries.length];
                onPick({ name, native: `:${name}:` });
              }
            } else if (
              event.key === "ArrowRight" ||
              event.key === "ArrowDown"
            ) {
              event.preventDefault();
              setHighlight((index) => Math.min(index + 1, total - 1));
            } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
              event.preventDefault();
              setHighlight((index) => Math.max(index - 1, 0));
            }
          }}
        />
        <button
          type="button"
          className="emoji-tone-button"
          aria-label={`Skin tone: ${TONE_LABELS[tone - 1]}`}
          aria-expanded={toneOpen}
          title="Skin tone"
          onMouseDown={(event) => event.preventDefault()}
          onClick={() => setToneOpen(!toneOpen)}
        >
          {TONES[tone - 1]}
        </button>
      </div>
      {toneOpen ? (
        <div className="emoji-tones" role="radiogroup" aria-label="Skin tone">
          {TONES.map((glyph, index) => (
            <button
              key={glyph}
              type="button"
              role="radio"
              aria-checked={tone === index + 1}
              aria-label={TONE_LABELS[index]}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => {
                setTone(index + 1);
                setPreferredSkinTone(index + 1);
                setToneOpen(false);
              }}
            >
              {glyph}
            </button>
          ))}
        </div>
      ) : null}
      {query ? null : (
        <div
          className="emoji-categories"
          role="tablist"
          aria-label="Emoji categories"
        >
          {tabs.map((tab) => (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={category === tab.id}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => setCategory(tab.id)}
            >
              {tab.label}
            </button>
          ))}
        </div>
      )}
      <p className="emoji-section-title">
        {query
          ? `Results for “${query}”`
          : tabs.find((tab) => tab.id === category)?.label}
      </p>
      <div className="emoji-grid" role="listbox" aria-label="Emoji">
        {entries.map((entry, index) => {
          const skin = emojiSkin(entry, entry.skins.length >= 6 ? tone : 1);
          return (
            <button
              key={entry.id}
              type="button"
              role="option"
              aria-selected={!!query && index === highlight}
              className={
                query && index === highlight ? "emoji-highlighted" : undefined
              }
              aria-label={`:${entry.id}:`}
              title={`:${entry.id}:`}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => choose(entry)}
            >
              {skin.native}
            </button>
          );
        })}
        {customMatches.map((name) => (
          <button
            key={`custom-${name}`}
            type="button"
            role="option"
            aria-selected={false}
            aria-label={`:${name}:`}
            title={`:${name}:`}
            className="emoji-custom"
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => onPick({ name, native: `:${name}:` })}
          >
            :{name}:
          </button>
        ))}
        {!entries.length && !customMatches.length ? (
          <p className="emoji-empty">No emoji found.</p>
        ) : null}
      </div>
    </div>
  );
}

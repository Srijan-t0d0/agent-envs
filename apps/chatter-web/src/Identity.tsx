// V7 lean: avatar menu, Edit profile, Set a status and Preferences dialogs.
import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  endSnooze,
  loadProfile,
  savePreferences,
  setOwnPresence,
  setOwnProfile,
  setSnooze,
  type BootstrapUser,
  type Preferences,
  type ProfileFields,
} from "./api";
import {
  emojiGlyphs,
  formatClock,
  preferencesSaved,
  statusOf,
} from "./identity-display";
import { Unavailable } from "./icons";
import {
  OwnProfilePanel,
  type ExistingDm,
  type ProfileSection,
} from "./Profile";
import "./identity.css";

const DAY = 86400;
/** Minutes until the next 09:00 in the user's zone (tz offset in seconds). */
function untilTomorrowMinutes(now: number, offset = 0) {
  const nextMorning =
    Math.floor((now + offset) / DAY) * DAY + DAY + 9 * 3600 - offset;
  return Math.ceil((nextMorning - now) / 60);
}
/** Minutes until next Monday 09:00 in the user's zone ("Until next week"). */
function untilNextWeekMinutes(now: number, offset = 0) {
  const day = Math.floor((now + offset) / DAY);
  const weekday = (day + 3) % 7; // Monday = 0; 1970-01-01 was a Thursday.
  const monday = (day + 7 - weekday) * DAY + 9 * 3600 - offset;
  return Math.ceil((monday - now) / 60);
}
/** The longest pause the backend accepts (366 days). */
const MAX_SNOOZE_MINUTES = 60 * 24 * 366;
/** "HH:MM" half-hour slots and their 12-hour labels, for time comboboxes. */
const HALF_HOURS = Array.from(
  { length: 48 },
  (_, i) =>
    `${String(Math.floor(i / 2)).padStart(2, "0")}:${i % 2 ? "30" : "00"}`,
);
function timeLabel(value: string) {
  const [h, m] = value.split(":").map(Number);
  return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`;
}
const EXPIRIES = [
  "never",
  "30m",
  "1h",
  "4h",
  "today",
  "week",
  "custom",
] as const;
type Expiry = (typeof EXPIRIES)[number];
const EXPIRY_LABEL: Record<Expiry, string> = {
  never: "Don't clear",
  "30m": "30 minutes",
  "1h": "1 hour",
  "4h": "4 hours",
  today: "Today",
  week: "This week",
  custom: "Choose a start and end time…",
};
/** Epoch seconds for a date ("YYYY-MM-DD") and time ("HH:MM") in a zone with this offset. */
function epochAt(date: string, time: string, offset = 0) {
  return Math.floor(Date.parse(`${date}T${time}:00Z`) / 1000) - offset;
}
function isoDay(now: number, offset = 0) {
  return new Date((now + offset) * 1000).toISOString().slice(0, 10);
}
function expiryAt(expiry: Expiry, now: number): number {
  if (expiry === "30m") return now + 1800;
  if (expiry === "1h") return now + 3600;
  if (expiry === "4h") return now + 4 * 3600;
  const endOfDay = Math.floor(now / DAY) * DAY + DAY - 1;
  if (expiry === "today") return endOfDay;
  if (expiry === "week") {
    // End of Sunday; 1970-01-01 was a Thursday, so Monday-based weekday is (d + 3) % 7.
    const weekday = (Math.floor(now / DAY) + 3) % 7;
    return endOfDay + (6 - weekday) * DAY;
  }
  return 0;
}
const PRESETS: { emoji: string; text: string; expiry: Expiry }[] = [
  { emoji: ":calendar:", text: "In a meeting", expiry: "1h" },
  { emoji: ":car:", text: "Commuting", expiry: "30m" },
  { emoji: ":face_with_thermometer:", text: "Out sick", expiry: "today" },
  { emoji: ":palm_tree:", text: "Vacationing", expiry: "never" },
  { emoji: ":house_with_garden:", text: "Working remotely", expiry: "today" },
];
const STATUS_EMOJI = [
  "speech_balloon",
  "calendar",
  "car",
  "face_with_thermometer",
  "palm_tree",
  "house_with_garden",
  "headphones",
  "coffee",
  "rocket",
  "eyes",
];

function Dialog({
  title,
  onClose,
  children,
}: {
  title: string;
  onClose(): void;
  children: ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  return (
    <dialog
      ref={dialog}
      className="identity-dialog"
      aria-label={title}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <header>
        <h2>{title}</h2>
        <button type="button" aria-label="Close" onClick={onClose}>
          ×
        </button>
      </header>
      {children}
    </dialog>
  );
}

function errorText(reason: unknown) {
  return reason instanceof Error ? reason.message : "Something went wrong.";
}

type EditableField =
  | "real_name"
  | "display_name"
  | "title"
  | "pronouns"
  | "name_pronunciation"
  | "phone"
  | "about_me"
  | "start_date";
const FIELD_LABELS: Record<EditableField, string> = {
  real_name: "Full name",
  display_name: "Display name",
  title: "Title",
  pronouns: "Pronouns",
  name_pronunciation: "Name pronunciation",
  phone: "Phone",
  about_me: "About me",
  start_date: "Start date",
};
/** Slack edits the own profile in sections; each opens its own dialog. */
const SECTIONS: Record<
  ProfileSection,
  { title: string; fields: EditableField[]; focus: EditableField }
> = {
  header: {
    title: "Edit your profile",
    fields: [
      "real_name",
      "display_name",
      "title",
      "pronouns",
      "name_pronunciation",
    ],
    focus: "real_name",
  },
  pronunciation: {
    title: "Edit your profile",
    fields: [
      "real_name",
      "display_name",
      "title",
      "pronouns",
      "name_pronunciation",
    ],
    focus: "name_pronunciation",
  },
  contact: {
    title: "Edit contact information",
    fields: ["phone"],
    focus: "phone",
  },
  about: { title: "Edit about me", fields: ["about_me"], focus: "about_me" },
  start: {
    title: "Add start date",
    fields: ["start_date"],
    focus: "start_date",
  },
};

export function EditProfileDialog({
  me,
  section = "header",
  onClose,
  onSaved,
}: {
  me: BootstrapUser;
  section?: ProfileSection;
  onClose(): void;
  onSaved(): void;
}) {
  const [fields, setFields] = useState<Record<EditableField, string>>();
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const { title, fields: shown, focus } = SECTIONS[section];
  useEffect(() => {
    const controller = new AbortController();
    loadProfile(me.id, controller.signal)
      .then((user) => {
        const profile = user.profile;
        setEmail(profile?.email ?? "");
        setFields({
          real_name: user.real_name,
          display_name: profile?.display_name ?? "",
          title: profile?.title ?? "",
          pronouns: profile?.pronouns ?? "",
          name_pronunciation: profile?.name_pronunciation ?? "",
          phone: profile?.phone ?? "",
          about_me: profile?.about_me ?? "",
          start_date: profile?.start_date ?? "",
        });
      })
      .catch(
        (reason) => !controller.signal.aborted && setError(errorText(reason)),
      );
    return () => controller.abort();
  }, [me.id]);
  return (
    <Dialog title={title} onClose={onClose}>
      {!fields ? (
        <p role="status">{error || "Loading profile…"}</p>
      ) : (
        <form
          onSubmit={async (event) => {
            event.preventDefault();
            setBusy(true);
            setError("");
            try {
              await setOwnProfile(
                Object.fromEntries(
                  shown.map((key) => [key, fields[key]]),
                ) as ProfileFields,
              );
              onSaved();
            } catch (reason) {
              setError(errorText(reason));
              setBusy(false);
            }
          }}
        >
          {section === "contact" && email ? (
            <p className="profile-readonly">
              <strong>Email address</strong> {email}
            </p>
          ) : null}
          {shown.map((key) => (
            <label key={key}>
              {FIELD_LABELS[key]}
              {key === "about_me" ? (
                <textarea
                  name={key}
                  rows={4}
                  maxLength={1000}
                  value={fields[key]}
                  autoFocus={key === focus}
                  onChange={(event) =>
                    setFields({ ...fields, [key]: event.target.value })
                  }
                />
              ) : (
                <input
                  name={key}
                  type={
                    key === "start_date"
                      ? "date"
                      : key === "phone"
                        ? "tel"
                        : "text"
                  }
                  placeholder={
                    key === "name_pronunciation"
                      ? "Zoe (pronounced 'zo-ee')"
                      : undefined
                  }
                  value={fields[key]}
                  autoFocus={key === focus}
                  onChange={(event) =>
                    setFields({ ...fields, [key]: event.target.value })
                  }
                />
              )}
            </label>
          ))}
          {error ? <p role="alert">{error}</p> : null}
          <footer>
            <button type="button" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="primary" disabled={busy}>
              Save Changes
            </button>
          </footer>
        </form>
      )}
    </Dialog>
  );
}

export function StatusDialog({
  me,
  now,
  onClose,
  onSaved,
}: {
  me: BootstrapUser;
  now: number;
  onClose(): void;
  onSaved(): void;
}) {
  const [emoji, setEmoji] = useState(me.status_emoji || ":speech_balloon:");
  const [text, setText] = useState(me.status_text ?? "");
  const [expiry, setExpiry] = useState<Expiry>("never");
  const offset = me.tz_offset ?? 0;
  const [endDate, setEndDate] = useState(() => isoDay(now, offset));
  const [endTime, setEndTime] = useState("17:00");
  const [pause, setPause] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function save(profile: ProfileFields, pauseUntil?: number) {
    setBusy(true);
    setError("");
    try {
      await setOwnProfile(profile);
      if (pauseUntil !== undefined) {
        // "Pause notifications until status is cleared": the backend ends the pause with the status.
        await setSnooze(
          pauseUntil
            ? Math.max(1, Math.ceil((pauseUntil - now) / 60))
            : MAX_SNOOZE_MINUTES,
        );
        preferencesSaved(await savePreferences({ status_pause: true }));
      }
      onSaved();
    } catch (reason) {
      setError(errorText(reason));
      setBusy(false);
    }
  }
  return (
    <Dialog title="Set a status" onClose={onClose}>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          const expiration =
            expiry === "custom"
              ? epochAt(endDate, endTime, offset)
              : expiryAt(expiry, now);
          if (expiry === "custom" && expiration <= now) {
            setError("Choose an end time in the future.");
            return;
          }
          void save(
            {
              status_text: text,
              status_emoji: emoji,
              status_expiration: expiration,
            },
            pause ? expiration : undefined,
          );
        }}
      >
        <div className="status-input">
          <select
            aria-label="Status emoji"
            value={emoji}
            onChange={(event) => setEmoji(event.target.value)}
          >
            {STATUS_EMOJI.map((name) => (
              <option key={name} value={`:${name}:`}>
                {emojiGlyphs[name]}
              </option>
            ))}
          </select>
          <input
            aria-label="What's your status?"
            placeholder="What's your status?"
            maxLength={100}
            autoFocus
            value={text}
            onChange={(event) => setText(event.target.value)}
          />
        </div>
        {!text ? (
          <ul className="status-presets" aria-label="Status suggestions">
            {PRESETS.map((preset) => (
              <li key={preset.text}>
                <button
                  type="button"
                  onClick={() => {
                    setEmoji(preset.emoji);
                    setText(preset.text);
                    setExpiry(preset.expiry);
                  }}
                >
                  {emojiGlyphs[preset.emoji.slice(1, -1)]} {preset.text}{" "}
                  <small>— {EXPIRY_LABEL[preset.expiry]}</small>
                </button>
              </li>
            ))}
          </ul>
        ) : null}
        <label>
          Duration
          <select
            aria-label="Duration"
            value={expiry}
            onChange={(event) => setExpiry(event.target.value as Expiry)}
          >
            {EXPIRIES.map((value) => (
              <option key={value} value={value}>
                {EXPIRY_LABEL[value]}
              </option>
            ))}
          </select>
        </label>
        {expiry === "custom" ? (
          <div className="status-custom-end">
            <label>
              End date
              <input
                type="date"
                aria-label="End date"
                value={endDate}
                min={isoDay(now, offset)}
                onChange={(event) => setEndDate(event.target.value)}
              />
            </label>
            <label>
              End time
              <select
                aria-label="End time"
                value={endTime}
                onChange={(event) => setEndTime(event.target.value)}
              >
                {HALF_HOURS.map((value) => (
                  <option key={value} value={value}>
                    {timeLabel(value)}
                  </option>
                ))}
              </select>
            </label>
          </div>
        ) : null}
        <label className="radio">
          <input
            type="checkbox"
            checked={pause}
            onChange={(event) => setPause(event.target.checked)}
          />
          Pause notifications until status is cleared
        </label>
        {error ? <p role="alert">{error}</p> : null}
        <footer>
          {me.status_text || me.status_emoji ? (
            <button
              type="button"
              disabled={busy}
              onClick={() => void save({ status_text: "", status_emoji: "" })}
            >
              Clear status
            </button>
          ) : (
            <button type="button" onClick={onClose}>
              Cancel
            </button>
          )}
          <button
            type="submit"
            className="primary"
            disabled={busy || !text.trim()}
          >
            Save
          </button>
        </footer>
      </form>
    </Dialog>
  );
}

const PREFERENCE_SECTIONS = [
  "Availability",
  "Notifications",
  "Navigation",
  "Home",
  "Appearance",
  "Messages & media",
  "Language & region",
  "Accessibility",
  "Mark as read",
  "Audio & video",
  "Connected accounts",
  "Privacy & visibility",
  "Advanced",
] as const;
type PreferenceSection = (typeof PREFERENCE_SECTIONS)[number];
const TIMEZONES: [string, string][] = [
  ["UTC", "(UTC+00:00) Coordinated Universal Time"],
  ["America/Los_Angeles", "(UTC-08:00) Pacific Time (US and Canada)"],
  ["America/Denver", "(UTC-07:00) Mountain Time (US and Canada)"],
  ["America/Chicago", "(UTC-06:00) Central Time (US and Canada)"],
  ["America/New_York", "(UTC-05:00) Eastern Time (US and Canada)"],
  ["Europe/London", "(UTC+00:00) London"],
  ["Europe/Berlin", "(UTC+01:00) Berlin, Paris, Rome"],
  ["Asia/Kolkata", "(UTC+05:30) Kolkata, Mumbai, New Delhi"],
  ["Asia/Tokyo", "(UTC+09:00) Tokyo"],
  ["Australia/Sydney", "(UTC+10:00) Sydney"],
];

type FlagKey =
  | "thread_replies"
  | "vip_override"
  | "activity_dms"
  | "activity_all_posts"
  | "activity_todos"
  | "tz_auto"
  | "cmd_f_search"
  | "cmd_k_switcher";
const FLAG_DEFAULTS: Record<FlagKey, boolean> = {
  thread_replies: true,
  vip_override: true,
  activity_dms: true,
  activity_all_posts: false,
  activity_todos: true,
  tz_auto: false,
  cmd_f_search: false,
  cmd_k_switcher: true,
};
const HOME_ITEMS: [string, string][] = [
  ["unreads", "Unreads"],
  ["huddles", "Huddles"],
  ["threads", "Threads"],
  ["saved", "Saved"],
  ["drafts", "Drafts & sent"],
  ["directories", "Directories"],
];
const DEFAULT_HOME = ["huddles", "threads", "saved", "drafts", "directories"];

export function PreferencesDialog({
  value,
  me,
  initialSection = "Notifications",
  onClose,
  onSaved,
  onChanged,
}: {
  value: Preferences;
  me?: BootstrapUser;
  initialSection?: PreferenceSection;
  onClose(): void;
  onSaved(value: Preferences): void;
  onChanged?(): void;
}) {
  const [error, setError] = useState("");
  const [section, setSection] = useState<PreferenceSection>(initialSection);
  const [keywords, setKeywords] = useState(value.keywords ?? "");
  // Home › Sort conversations by: shared with the sidebar's "Filter and sort" (localStorage).
  const [sidebarSort, setSidebarSort] = useState(
    () => localStorage.getItem("chatter.sidebar.sort") ?? "alpha",
  );
  const tabs = useRef<HTMLDivElement>(null);
  // Channel keywords save shortly after typing stops (and on blur), like Slack's immediate prefs.
  useEffect(() => {
    if (keywords === (value.keywords ?? "")) return;
    const timer = window.setTimeout(() => void change({ keywords }), 700);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [keywords]);
  async function change(changes: Partial<Preferences>) {
    setError("");
    try {
      onSaved(await savePreferences(changes));
      if ("timezone" in changes) onChanged?.();
    } catch (reason) {
      setError(errorText(reason));
    }
  }
  function group<
    K extends
      | "theme"
      | "name_display"
      | "time_format"
      | "notifications"
      | "mark_read"
      | "enter_behavior"
      | "sidebar_filter"
      | "search_sort",
  >(
    key: K,
    legend: string,
    options: [NonNullable<Preferences[K]>, string][],
    fallback?: Preferences[K],
  ) {
    return (
      <fieldset>
        <legend>{legend}</legend>
        {options.map(([option, label]) => (
          <label key={option} className="radio">
            <input
              type="radio"
              name={key}
              checked={(value[key] ?? fallback) === option}
              onChange={() => void change({ [key]: option })}
            />
            {label}
          </label>
        ))}
      </fieldset>
    );
  }
  function check(key: FlagKey, label: string) {
    const on = value[key] ?? FLAG_DEFAULTS[key];
    return (
      <label className="radio">
        <input
          type="checkbox"
          checked={on}
          onChange={() => void change({ [key]: !on })}
        />
        {label}
      </label>
    );
  }
  function timeSelect(
    key: "reminder_time" | "work_start" | "work_end",
    label: string,
    fallback: string,
  ) {
    return (
      <label>
        {label}
        <select
          aria-label={label.replace(/:$/, "")}
          value={value[key] ?? fallback}
          onChange={(event) => void change({ [key]: event.target.value })}
        >
          {HALF_HOURS.map((slot) => (
            <option key={slot} value={slot}>
              {timeLabel(slot)}
            </option>
          ))}
        </select>
      </label>
    );
  }
  const away = me?.presence === "away";
  const home = value.home_show ?? DEFAULT_HOME;
  function panel() {
    switch (section) {
      case "Availability":
        return (
          <>
            <fieldset>
              <legend>Working hours</legend>
              <p className="preferences-hint">
                You'll only receive notifications in the hours you choose.
                Outside of those times, notifications will be paused.
              </p>
              <label>
                Allow notifications:
                <select
                  aria-label="Allow notifications"
                  value={value.work_days ?? "weekdays"}
                  onChange={(event) =>
                    void change({
                      work_days: event.target.value as "every_day" | "weekdays",
                    })
                  }
                >
                  <option value="every_day">Every day</option>
                  <option value="weekdays">Weekdays</option>
                </select>
              </label>
              {timeSelect("work_start", "Start time", "09:00")}
              {timeSelect("work_end", "End time", "17:00")}
              {(value.work_days ?? "weekdays") === "weekdays" ? (
                <p className="preferences-hint">
                  You won't receive notifications on Saturday or Sunday.
                </p>
              ) : null}
            </fieldset>
            <fieldset>
              <legend>Away</legend>
              <label className="radio">
                <input
                  type="checkbox"
                  checked={away}
                  disabled={!me}
                  onChange={async () => {
                    setError("");
                    try {
                      await setOwnPresence(away ? "auto" : "away");
                      onChanged?.();
                    } catch (reason) {
                      setError(errorText(reason));
                    }
                  }}
                />
                Set yourself as away
              </label>
            </fieldset>
          </>
        );
      case "Notifications":
        return (
          <>
            <label>
              What to notify you about
              <select
                aria-label="What to notify you about"
                value={value.notifications}
                onChange={(event) =>
                  void change({
                    notifications: event.target
                      .value as Preferences["notifications"],
                  })
                }
              >
                <option value="all">Everything</option>
                <option value="mentions">Mentions and direct messages</option>
                {value.notifications === "nothing" ? (
                  <option value="nothing">Nothing</option>
                ) : null}
              </select>
            </label>
            <fieldset>
              <legend>Also notify you about:</legend>
              {check("thread_replies", "Thread replies")}
              {check(
                "vip_override",
                "Messages from VIPs, even if notifications are paused",
              )}
            </fieldset>
            <fieldset>
              <legend>What to show in Activity</legend>
              <p className="preferences-hint">
                You'll always see mentions, reactions, and thread replies.
              </p>
              {check("activity_dms", "DMs and group DMs")}
              {check(
                "activity_all_posts",
                'Channels with notifications set to "All new posts"',
              )}
              {check("activity_todos", "To-do reminders")}
            </fieldset>
            <label>
              Channel keywords
              <textarea
                aria-label="Channel keywords"
                rows={2}
                maxLength={1000}
                value={keywords}
                onChange={(event) => setKeywords(event.target.value)}
                onBlur={() => {
                  if (keywords !== (value.keywords ?? ""))
                    void change({ keywords });
                }}
              />
              <small className="preferences-hint">
                Use commas to separate each keyword. Keywords are not case
                sensitive.
              </small>
            </label>
            <fieldset>
              <legend>Reminders</legend>
              {timeSelect(
                "reminder_time",
                "Set a default time for reminder notifications:",
                "09:00",
              )}
            </fieldset>
          </>
        );
      case "Home":
        return (
          <>
            <fieldset>
              <legend>Always show in the sidebar:</legend>
              {HOME_ITEMS.map(([item, label]) => (
                <label key={item} className="radio">
                  <input
                    type="checkbox"
                    checked={home.includes(item)}
                    onChange={() =>
                      void change({
                        home_show: home.includes(item)
                          ? home.filter((v) => v !== item)
                          : [...home, item],
                      })
                    }
                  />
                  {label}
                </label>
              ))}
            </fieldset>
            {group(
              "sidebar_filter",
              "Filter conversations by:",
              [
                ["active", "Active only"],
                ["unreads", "Unreads"],
                ["mentions", "Mentions"],
                ["all", "All"],
              ],
              "all",
            )}
            <fieldset>
              <legend>Sort conversations by:</legend>
              {(
                [
                  ["alpha", "A–Z"],
                  ["recent", "Most recent"],
                  [
                    "mixed",
                    "Channels alphabetically and DMs by recent activity",
                  ],
                ] as const
              ).map(([option, label]) => (
                <label key={option} className="radio">
                  <input
                    type="radio"
                    name="sidebar_sort"
                    checked={sidebarSort === option}
                    onChange={() => {
                      localStorage.setItem("chatter.sidebar.sort", option);
                      setSidebarSort(option);
                    }}
                  />
                  {label}
                </label>
              ))}
            </fieldset>
          </>
        );
      case "Appearance":
        return group("theme", "Color Mode", [
          ["light", "Light"],
          ["dark", "Dark"],
          ["system", "System"],
        ]);
      case "Messages & media":
        return group("name_display", "Names", [
          ["real_name", "Full & display names"],
          ["display_name", "Just display names"],
        ]);
      case "Language & region":
        return (
          <>
            <label>
              Language
              <select
                aria-label="Language"
                value={value.language ?? "en-US"}
                onChange={(event) =>
                  void change({
                    language: event.target.value as "en-US" | "en-GB",
                  })
                }
              >
                <option value="en-US">English (US)</option>
                <option value="en-GB">English (UK)</option>
              </select>
            </label>
            <fieldset>
              <legend>Time zone</legend>
              <label className="radio">
                <input
                  type="checkbox"
                  checked={value.tz_auto ?? false}
                  onChange={() => {
                    const auto = !(value.tz_auto ?? false);
                    const local =
                      Intl.DateTimeFormat().resolvedOptions().timeZone;
                    void change(
                      auto && TIMEZONES.some(([zone]) => zone === local)
                        ? { tz_auto: true, timezone: local }
                        : { tz_auto: auto },
                    );
                  }}
                />
                Set time zone automatically
              </label>
              <label>
                Time zone
                <select
                  aria-label="Time zone"
                  disabled={value.tz_auto ?? false}
                  value={value.timezone}
                  onChange={(event) =>
                    void change({ timezone: event.target.value })
                  }
                >
                  {TIMEZONES.map(([zone, label]) => (
                    <option key={zone} value={zone}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
            </fieldset>
            {group("time_format", "Clock", [
              ["12h", "12-hour (1:00 PM)"],
              ["24h", "24-hour (13:00)"],
            ])}
          </>
        );
      case "Mark as read":
        return group("mark_read", "When I view a channel:", [
          [
            "where_left",
            "Start me where I left off, and mark the channel read",
          ],
          [
            "newest_read",
            "Start me at the newest message, and mark the channel read",
          ],
          [
            "newest_unread",
            "Start me at the newest message, but leave unseen messages unread",
          ],
        ]);
      case "Advanced":
        return (
          <>
            {group(
              "enter_behavior",
              "When writing a message, press Enter to…",
              [
                ["send", "Send the message"],
                ["newline", "Start a new line (use Ctrl Enter to send)"],
              ],
            )}
            <fieldset>
              <legend>Search options</legend>
              {check("cmd_f_search", "⌘F starts a Slack search")}
              {check("cmd_k_switcher", "⌘K starts the Quick Switcher")}
            </fieldset>
            {group(
              "search_sort",
              "Sort option default:",
              [
                ["relevant", "Most relevant"],
                ["last_used", "Last used"],
              ],
              "relevant",
            )}
          </>
        );
      default:
        return (
          <p className="preferences-empty">
            There are no {section} settings to change in this workspace.
          </p>
        );
    }
  }
  const id = (name: string) =>
    `preferences-${name.replace(/\W+/g, "-").toLowerCase()}`;
  return (
    <Dialog title="Preferences" onClose={onClose}>
      <div className="preferences-layout">
        <div
          ref={tabs}
          role="tablist"
          aria-label="Preference sections"
          aria-orientation="vertical"
          className="preferences-tabs"
          onKeyDown={(event) => {
            if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
            event.preventDefault();
            const index = PREFERENCE_SECTIONS.indexOf(section);
            const next =
              PREFERENCE_SECTIONS[
                (index +
                  (event.key === "ArrowDown" ? 1 : -1) +
                  PREFERENCE_SECTIONS.length) %
                  PREFERENCE_SECTIONS.length
              ];
            setSection(next);
            requestAnimationFrame(() =>
              tabs.current
                ?.querySelector<HTMLButtonElement>(`#${id(next)}-tab`)
                ?.focus(),
            );
          }}
        >
          {PREFERENCE_SECTIONS.map((name) => (
            <button
              key={name}
              type="button"
              role="tab"
              id={`${id(name)}-tab`}
              aria-selected={name === section}
              aria-controls={id(name)}
              tabIndex={name === section ? 0 : -1}
              onClick={() => setSection(name)}
            >
              {name}
            </button>
          ))}
        </div>
        <div
          role="tabpanel"
          id={id(section)}
          aria-labelledby={`${id(section)}-tab`}
          className="preferences-panel"
        >
          <h3>{section}</h3>
          {panel()}
        </div>
      </div>
      {error ? <p role="alert">{error}</p> : null}
      <footer>
        <button type="button" className="primary" onClick={onClose}>
          Done
        </button>
      </footer>
    </Dialog>
  );
}

export type IdentityModal =
  | "own-profile"
  | "status"
  | "preferences"
  | "preferences-availability"
  | `profile${"" | "-pronunciation" | "-contact" | "-about" | "-start"}`;
export function profileModal(
  section: ProfileSection = "header",
): IdentityModal {
  return section === "header" ? "profile" : `profile-${section}`;
}
function modalSection(modal: IdentityModal): ProfileSection | undefined {
  if (modal === "profile") return "header";
  return modal.startsWith("profile-")
    ? (modal.slice(8) as ProfileSection)
    : undefined;
}

/** Everything the avatar menu opens: the own Profile panel and the identity dialogs. */
export function IdentityLayer({
  modal,
  setModal,
  me,
  worldTime,
  preferences,
  refreshKey,
  existingDm,
  onMessage,
  onChanged,
  onPreferences,
  team,
}: {
  team?: string;
  modal: IdentityModal | undefined;
  setModal(modal: IdentityModal | undefined): void;
  me: BootstrapUser | undefined;
  worldTime: number;
  preferences: Preferences | undefined;
  refreshKey: number;
  existingDm: ExistingDm;
  onMessage(id: string): void;
  onChanged(): void;
  onPreferences(value: Preferences): void;
}) {
  const [panel, setPanel] = useState(false);
  useEffect(() => {
    if (modal !== "own-profile") return;
    setPanel(true);
    setModal(undefined);
  }, [modal, setModal]);
  const section = modal ? modalSection(modal) : undefined;
  return (
    <>
      {panel && me ? (
        <OwnProfilePanel
          userId={me.id}
          worldTime={worldTime}
          refreshKey={refreshKey}
          existingDm={existingDm}
          onMessage={onMessage}
          onEditProfile={(next) => setModal(profileModal(next))}
          onSetStatus={() => setModal("status")}
          onPreferences={() => setModal("preferences")}
          onChanged={onChanged}
          away={me.presence === "away"}
          team={team}
          onClose={() => setPanel(false)}
        />
      ) : null}
      {section && me ? (
        <EditProfileDialog
          me={me}
          section={section}
          onClose={() => setModal(undefined)}
          onSaved={onChanged}
        />
      ) : modal === "status" && me ? (
        <StatusDialog
          me={me}
          now={worldTime}
          onClose={() => setModal(undefined)}
          onSaved={onChanged}
        />
      ) : (modal === "preferences" || modal === "preferences-availability") &&
        preferences ? (
        <PreferencesDialog
          value={preferences}
          me={me}
          initialSection={
            modal === "preferences" ? "Notifications" : "Availability"
          }
          onClose={() => setModal(undefined)}
          onSaved={onPreferences}
          onChanged={onChanged}
        />
      ) : null}
    </>
  );
}

/** User menu › Notifications › Custom…: "Pause notifications until…" a date and time. */
function PauseDialog({
  me,
  now,
  onClose,
  onPaused,
}: {
  me: BootstrapUser;
  now: number;
  onClose(): void;
  onPaused(): void;
}) {
  const offset = me.tz_offset ?? 0;
  const local = now + offset;
  // Default: today, at the next half hour.
  const [date, setDate] = useState(() => isoDay(now, offset));
  const [time, setTime] = useState(
    () => HALF_HOURS[Math.min(47, Math.floor((local % DAY) / 1800) + 1)],
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return (
    <Dialog title="Pause notifications until…" onClose={onClose}>
      <form
        onSubmit={async (event) => {
          event.preventDefault();
          const until = epochAt(date, time, offset);
          if (!(until > now)) {
            setError("Choose a time in the future.");
            return;
          }
          setBusy(true);
          setError("");
          try {
            await setSnooze(
              Math.min(MAX_SNOOZE_MINUTES, Math.ceil((until - now) / 60)),
            );
            onPaused();
          } catch (reason) {
            setError(errorText(reason));
            setBusy(false);
          }
        }}
      >
        <label>
          Date
          <input
            type="date"
            aria-label="Date to snooze notifications until"
            value={date}
            min={isoDay(now, offset)}
            onChange={(event) => setDate(event.target.value)}
          />
        </label>
        <label>
          Time
          <select
            aria-label="Time"
            value={time}
            onChange={(event) => setTime(event.target.value)}
          >
            {HALF_HOURS.map((slot) => (
              <option key={slot} value={slot}>
                {timeLabel(slot)}
              </option>
            ))}
          </select>
        </label>
        {error ? <p role="alert">{error}</p> : null}
        <footer>
          <button type="button" onClick={onClose}>
            Close
          </button>
          <button type="submit" className="primary" disabled={busy}>
            Pause Notifications
          </button>
        </footer>
      </form>
    </Dialog>
  );
}

export function SignedOut({
  team,
  onSignIn,
}: {
  team: string;
  onSignIn(): void;
}) {
  return (
    <div
      className="signed-out"
      role="dialog"
      aria-modal="true"
      aria-labelledby="signed-out-title"
    >
      <div>
        <h1 id="signed-out-title">You’ve signed out of {team}</h1>
        <p>Sign back in to continue where you left off.</p>
        <button type="button" className="primary" autoFocus onClick={onSignIn}>
          Sign in to {team}
        </button>
      </div>
    </div>
  );
}

export function SelfMenu({
  me,
  now,
  team = "Chatter",
  onOpen,
  onChanged,
}: {
  me: BootstrapUser | undefined;
  now: number;
  team?: string;
  onOpen(modal: IdentityModal): void;
  onChanged(): void;
}) {
  const [open, setOpen] = useState(false);
  const [notifications, setNotifications] = useState(false);
  const [signedOut, setSignedOut] = useState(false);
  const [customPause, setCustomPause] = useState(false);
  const [error, setError] = useState("");
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  useEffect(() => {
    if (!open) setNotifications(false);
  }, [open]);
  const away = me?.presence === "away";
  const snoozed = (me?.dnd_snooze_until ?? 0) > now;
  const status = statusOf(me);
  async function act(action: Promise<unknown>) {
    setError("");
    try {
      await action;
      setOpen(false);
      onChanged();
    } catch (reason) {
      setError(errorText(reason));
    }
  }
  function choose(modal: IdentityModal) {
    setOpen(false);
    onOpen(modal);
  }
  return (
    <div
      className="self-menu"
      ref={root}
      onKeyDown={(event) => {
        if (event.key !== "Escape") return;
        if (notifications) setNotifications(false);
        else setOpen(false);
      }}
    >
      <button
        className="self-avatar"
        aria-label={`${me?.real_name ?? "You"}, ${away ? "away" : "active"}${snoozed ? ", notifications paused" : ""}`}
        aria-haspopup="menu"
        aria-expanded={open}
        title={me?.real_name ?? "Test user"}
        onClick={() => setOpen(!open)}
      >
        {me?.real_name
          .split(" ")
          .map((s) => s[0])
          .join("") ?? "…"}
        <span
          className={`presence-dot${away ? " is-away" : ""}`}
          aria-hidden="true"
        />
        {snoozed ? (
          <span className="dnd-badge" aria-hidden="true">
            z
          </span>
        ) : null}
      </button>
      {open && me ? (
        <div
          className="self-menu-popover"
          role="menu"
          aria-label="Your account"
        >
          <div className="self-menu-head">
            <strong>{me.real_name}</strong>
            <span>{away ? "Away" : "Active"}</span>
          </div>
          <button
            role="menuitem"
            className="status-entry"
            onClick={() => choose("status")}
          >
            {status
              ? `${status.emoji} ${status.text}`
              : "😀 Update your status"}
          </button>
          {status ? (
            <button
              role="menuitem"
              onClick={() =>
                void act(setOwnProfile({ status_text: "", status_emoji: "" }))
              }
            >
              Clear status
            </button>
          ) : null}
          <hr />
          <button
            role="menuitem"
            onClick={() => void act(setOwnPresence(away ? "auto" : "away"))}
          >
            Set yourself as <strong>{away ? "active" : "away"}</strong>
          </button>
          <div className="self-submenu-anchor">
            <button
              role="menuitem"
              aria-haspopup="menu"
              aria-label={snoozed ? "Notifications, paused" : "Notifications"}
              aria-expanded={notifications}
              className="self-submenu-trigger"
              onClick={() => setNotifications(!notifications)}
              onKeyDown={(event) => {
                if (event.key === "ArrowRight") {
                  event.preventDefault();
                  setNotifications(true);
                }
              }}
            >
              <span>Notifications</span>
              <span className="self-submenu-note">
                {snoozed
                  ? `Paused until ${formatClock(new Date((me.dnd_snooze_until ?? 0) * 1000))}`
                  : "On"}
              </span>
              <span aria-hidden="true">›</span>
            </button>
            {notifications ? (
              <div
                className="self-submenu"
                role="menu"
                aria-label="Notifications"
                onKeyDown={(event) => {
                  if (event.key === "ArrowLeft" || event.key === "Escape") {
                    event.preventDefault();
                    event.stopPropagation();
                    setNotifications(false);
                    (
                      event.currentTarget
                        .previousElementSibling as HTMLElement | null
                    )?.focus();
                  }
                }}
              >
                {snoozed ? (
                  <button
                    role="menuitem"
                    autoFocus
                    onClick={() => void act(endSnooze())}
                  >
                    Resume notifications
                  </button>
                ) : null}
                <p className="snooze-note">Pause notifications for…</p>
                {(
                  [
                    ["30 minutes", 30],
                    ["1 hour", 60],
                    ["2 hours", 120],
                    [
                      "Until tomorrow",
                      untilTomorrowMinutes(now, me.tz_offset ?? 0),
                    ],
                    [
                      "Until next week",
                      untilNextWeekMinutes(now, me.tz_offset ?? 0),
                    ],
                  ] as const
                ).map(([label, minutes], index) => (
                  <button
                    key={label}
                    role="menuitem"
                    autoFocus={!snoozed && index === 0}
                    onClick={() => void act(setSnooze(minutes))}
                  >
                    {label}
                  </button>
                ))}
                <button
                  role="menuitem"
                  onClick={() => {
                    setOpen(false);
                    setCustomPause(true);
                  }}
                >
                  Custom…
                </button>
                <hr />
                <button
                  role="menuitem"
                  onClick={() => choose("preferences-availability")}
                >
                  Edit your working hours
                </button>
              </div>
            ) : null}
          </div>
          <hr />
          <button role="menuitem" onClick={() => choose("own-profile")}>
            Profile
          </button>
          <button role="menuitem" onClick={() => choose("preferences")}>
            Preferences
          </button>
          <hr />
          <Unavailable name="Account settings">Account settings</Unavailable>
          <Unavailable name="Upgrade">Upgrade {team}</Unavailable>
          <hr />
          <button
            role="menuitem"
            onClick={() => {
              setOpen(false);
              setSignedOut(true);
            }}
          >
            Sign out of {team}
          </button>
          {error ? <p role="alert">{error}</p> : null}
        </div>
      ) : null}
      {signedOut ? (
        <SignedOut team={team} onSignIn={() => setSignedOut(false)} />
      ) : null}
      {customPause && me ? (
        <PauseDialog
          me={me}
          now={now}
          onClose={() => setCustomPause(false)}
          onPaused={() => {
            setCustomPause(false);
            onChanged();
          }}
        />
      ) : null}
    </div>
  );
}

import { useEffect, useRef, useState } from "react";
import {
  addReminder,
  clearActivity,
  clearActivityBefore,
  getPermalink,
  loadActivityRows,
  markActivity,
  setSaved,
  setSavedCompleted,
  type ActivityFilter,
  type ActivityItem,
  type ActivityRow,
  type Workspace,
} from "./api";
import { emojify } from "./emoji";
import { formatShortDateTime, personName } from "./identity-display";
import { ChoiceMenu, MenuButton } from "./Later";
import { reminderPresets, writeClipboard } from "./MessageMenu";
import "./activity.css";

// Parity batch 6 (G3): All / DMs / Mentions / Threads tabs plus tabs added
// from "+" (Reactions); Unreads toggle, search, Detailed/Dense.
// B4 (AT2/AT3): row Clear / More actions, Select all + Select options with
// "Mark selected as read" / "Clear selected", Settings and the Filters dialog.
const baseFilters: [ActivityFilter, string][] = [
  ["all", "All"],
  ["dms", "DMs"],
  ["mentions", "Mentions"],
  ["threads", "Threads"],
];
const extraFilters: [ActivityFilter, string][] = [["reactions", "Reactions"]];
const kindLabel: Record<ActivityItem["kind"], string> = {
  mention: "Mention",
  thread_reply: "Thread reply",
  dm: "Direct message",
  reaction: "Reaction",
};
const timeFormat = { format: formatShortDateTime };
const tabsKey = "chatter:activity:tabs";
const showKey = "chatter:activity:show";
const SLACKBOT = "USLACKBOT";

// Filters › "Filter by" sources. Kinds without matching items in Chatter
// (channel posts, invitations, apps) are offered but never match.
type Source =
  | "dms"
  | "mentions"
  | "threads"
  | "channels"
  | "reactions"
  | "invitations"
  | "apps"
  | "reminders";
const sources: [Source, string][] = [
  ["dms", "DMs"],
  ["mentions", "Mentions"],
  ["threads", "Threads"],
  ["channels", 'Channels set to "all new posts"'],
  ["reactions", "Reactions"],
  ["invitations", "Invitations"],
  ["apps", "Apps"],
  ["reminders", "Reminders"],
];
function sourceOf(item: ActivityItem): Source {
  if (item.kind === "dm") return item.user === SLACKBOT ? "reminders" : "dms";
  if (item.kind === "mention") return "mentions";
  if (item.kind === "reaction") return "reactions";
  return "threads";
}
type Show = { dms: boolean; channels: boolean; reminders: boolean };
const showOptions: [keyof Show, string][] = [
  ["dms", "DMs and group DMs"],
  ["channels", 'Channels set to "All new posts"'],
  ["reminders", "Reminders from to-dos"],
];

function storedTabs(): ActivityFilter[] {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(tabsKey) ?? "[]");
    return Array.isArray(value)
      ? extraFilters.map(([id]) => id).filter((id) => value.includes(id))
      : [];
  } catch {
    return [];
  }
}
function storedShow(): Show {
  try {
    return {
      dms: true,
      channels: true,
      reminders: true,
      ...(JSON.parse(localStorage.getItem(showKey) ?? "{}") as Partial<Show>),
    };
  } catch {
    return { dms: true, channels: true, reminders: true };
  }
}
const keyOf = (item: ActivityItem) =>
  `${item.kind}:${item.channel}:${item.ts}:${item.reaction_id ?? ""}`;

/** B4 (AT3): Filters → dialog "Filter by"; choices apply to the list at once. */
function FilterDialog({
  chosen,
  cleared,
  onChange,
  onClose,
}: {
  chosen: Source[];
  cleared: boolean;
  onChange(chosen: Source[], cleared: boolean): void;
  onClose(): void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  return (
    <dialog
      ref={dialog}
      className="activity-dialog"
      aria-label="Filter by"
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <header>
        <h2>Filter by</h2>
        <button type="button" aria-label="Close" onClick={onClose}>
          ×
        </button>
      </header>
      <fieldset>
        <legend>Notifications from</legend>
        {sources.map(([id, label]) => (
          <label key={id}>
            <input
              type="checkbox"
              checked={chosen.includes(id)}
              onChange={(event) =>
                onChange(
                  event.target.checked
                    ? [...chosen, id]
                    : chosen.filter((x) => x !== id),
                  cleared,
                )
              }
            />
            {label}
          </label>
        ))}
      </fieldset>
      <fieldset>
        <legend>Additional Filters</legend>
        <label>
          <input
            type="checkbox"
            checked={cleared}
            onChange={(event) => onChange(chosen, event.target.checked)}
          />
          Cleared items
        </label>
      </fieldset>
      <footer>
        <button
          type="button"
          disabled={!chosen.length && !cleared}
          onClick={() => onChange([], false)}
        >
          Clear filters
        </button>
        <button type="button" className="activity-primary" onClick={onClose}>
          Done
        </button>
      </footer>
    </dialog>
  );
}

export function Activity({
  workspace,
  refreshKey,
  onOpen,
}: {
  workspace: Workspace;
  /** Changes whenever polling sees new activity, so the list stays fresh. */
  refreshKey: number;
  onOpen(item: ActivityItem): void;
}) {
  const [filter, setFilter] = useState<ActivityFilter>("all");
  const [extra, setExtra] = useState<ActivityFilter[]>(storedTabs);
  const [adding, setAdding] = useState(false);
  const [unreadsOnly, setUnreadsOnly] = useState(false);
  const [dense, setDense] = useState(false);
  const [search, setSearch] = useState("");
  const [items, setItems] = useState<ActivityRow[]>();
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [selecting, setSelecting] = useState(false);
  const [show, setShow] = useState<Show>(storedShow);
  const [filtering, setFiltering] = useState(false);
  const [chosen, setChosen] = useState<Source[]>([]);
  const [withCleared, setWithCleared] = useState(false);
  const [customFor, setCustomFor] = useState<string | null>(null);
  const [custom, setCustom] = useState("");
  const plus = useRef<HTMLDivElement>(null);
  // DMs (and Slackbot reminders) have their own feed; merge it when filtering by them.
  const needDms =
    filter !== "dms" &&
    (chosen.includes("dms") || chosen.includes("reminders"));
  useEffect(() => {
    const abort = new AbortController();
    Promise.all([
      loadActivityRows(filter, withCleared, abort.signal),
      needDms
        ? loadActivityRows("dms", withCleared, abort.signal)
        : Promise.resolve([]),
    ])
      .then(([rows, dms]) => {
        setItems(
          needDms
            ? [...rows, ...dms].sort((a, b) => Number(b.ts) - Number(a.ts))
            : rows,
        );
        setError("");
      })
      .catch((reason: unknown) => {
        if (!abort.signal.aborted)
          setError(
            reason instanceof Error ? reason.message : "Activity unavailable.",
          );
      });
    return () => abort.abort();
  }, [filter, refreshKey, refresh, withCleared, needDms]);
  useEffect(() => {
    setSelected(new Set());
    setSelecting(false);
  }, [filter]);
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(""), 5000);
    return () => clearTimeout(timer);
  }, [notice]);
  useEffect(() => {
    if (!adding) return;
    const close = (event: MouseEvent) => {
      if (!plus.current?.contains(event.target as Node)) setAdding(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [adding]);
  // Full or display name per preference (Slack: "Mention in Ben Ortiz" for a DM).
  const userName = (id: string) =>
    personName(workspace.users.find((item) => item.id === id)) || id;
  const place = (id: string) => {
    const channel = workspace.channels.find((item) => item.id === id);
    if (!channel) return "a conversation";
    if (channel.is_im || channel.is_mpim)
      return (
        (channel.members ?? [])
          .filter((member) => member !== workspace.userId)
          .map(userName)
          .join(", ") || "yourself"
      );
    return `#${channel.name}`;
  };
  const plain = (text: string) =>
    emojify(text)
      .replace(/<@([A-Z0-9]+)>/g, (_, id: string) => `@${userName(id)}`)
      .replace(/<#([A-Z0-9]+)>/g, (_, id: string) => place(id))
      .replace(/<([^|>]+)\|([^>]+)>/g, "$2");
  async function act(action: () => Promise<unknown>, done = "") {
    try {
      await action();
      setError("");
      if (done) setNotice(done);
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : "Could not update activity.",
      );
    }
    setRefresh((value) => value + 1);
  }
  function addTab(id: ActivityFilter) {
    const next = [...extra, id];
    setExtra(next);
    setAdding(false);
    setFilter(id);
    try {
      localStorage.setItem(tabsKey, JSON.stringify(next));
    } catch {
      // Storage unavailable: the tab lasts for this visit.
    }
  }
  function toggleShow(key: keyof Show) {
    const next = { ...show, [key]: !show[key] };
    setShow(next);
    try {
      localStorage.setItem(showKey, JSON.stringify(next));
    } catch {
      // Storage unavailable: the setting lasts for this visit.
    }
  }
  function open(item: ActivityItem) {
    // Opening a conversation reads its messages; reactions keep their own state.
    if (item.kind === "reaction" && item.unread)
      void markActivity([item], true).catch(() => {});
    onOpen(item);
  }
  const filters = [
    ...baseFilters,
    ...extraFilters.filter(([id]) => extra.includes(id)),
  ];
  const available = extraFilters.filter(([id]) => !extra.includes(id));
  const needle = search.trim().toLowerCase();
  const shown = (items ?? []).filter((item) => {
    const source = sourceOf(item);
    if (source === "dms" && !show.dms) return false;
    if (source === "reminders" && !show.reminders) return false;
    if (chosen.length && !chosen.includes(source)) return false;
    if (withCleared && !item.cleared) return false;
    return (
      (!unreadsOnly || item.unread) &&
      (!needle ||
        `${userName(item.user)} ${place(item.channel)} ${plain(item.text)}`
          .toLowerCase()
          .includes(needle))
    );
  });
  const picked = shown.filter((item) => selected.has(keyOf(item)));
  const allPicked = shown.length > 0 && picked.length === shown.length;
  const choose = (rows: ActivityItem[]) => {
    setSelected(new Set(rows.map(keyOf)));
    setSelecting(true);
  };
  const unselect = () => {
    setSelected(new Set());
    setSelecting(false);
  };
  const summary = (item: ActivityItem) =>
    item.kind === "reaction"
      ? `${userName(item.user)} reacted ${emojify(`:${item.reaction}:`)} to your message in ${place(item.channel)}`
      : `${kindLabel[item.kind]} from ${userName(item.user)} in ${place(item.channel)}`;
  const tabName = filters.find(([id]) => id === filter)?.[1] ?? "Activity";
  const filterCount = chosen.length + (withCleared ? 1 : 0);
  function remind(item: ActivityItem, time: string, label: string) {
    void act(async () => {
      await addReminder("this message", time, {
        channel: item.channel,
        ts: item.ts,
      });
      window.dispatchEvent(new CustomEvent("chatter:reminders"));
    }, `Reminder set ${label.toLowerCase()}.`);
  }
  function moreItems(item: ActivityRow) {
    const key = keyOf(item);
    return [
      {
        label: item.unread ? "Mark as read" : "Mark as unread",
        run: () => void act(() => markActivity([item], item.unread)),
      },
      {
        label: "Add to-do",
        run: () =>
          void act(async () => {
            await setSaved(item.channel, item.ts, true);
            await setSavedCompleted(item.channel, item.ts, false, true);
            window.dispatchEvent(new CustomEvent("chatter:saved"));
          }, "Added to your to-dos."),
      },
      {
        label: "Remind me about this",
        run: () => {},
        items: [
          ...reminderPresets.map(([label, time]) => ({
            label,
            run: () => remind(item, time, label),
          })),
          { label: "Custom…", run: () => setCustomFor(key) },
        ],
      },
      {
        label: "Copy link",
        run: () =>
          void act(
            async () =>
              writeClipboard(await getPermalink(item.channel, item.ts)),
            "Link copied to clipboard.",
          ),
      },
      {
        label: "Clear all before…",
        run: () =>
          void act(
            () => clearActivityBefore(item.ts),
            "Cleared all activity up to this item.",
          ),
      },
      { label: "Open in home", run: () => open(item) },
    ];
  }
  return (
    <div className={`people-view activity-view${dense ? " is-dense" : ""}`}>
      <header className="activity-header">
        <h1>Activity</h1>
        <div className="activity-actions" role="toolbar" aria-label="Actions">
          <div
            className="activity-density"
            role="group"
            aria-label="Layout density"
          >
            <button
              type="button"
              aria-pressed={!dense}
              onClick={() => setDense(false)}
            >
              Detailed
            </button>
            <button
              type="button"
              aria-pressed={dense}
              onClick={() => setDense(true)}
            >
              Dense
            </button>
          </div>
          <ChoiceMenu
            label="Settings"
            ariaLabel="Settings"
            choices={showOptions.map(([key, label]) => ({
              label,
              checked: show[key],
              toggle: () => toggleShow(key),
            }))}
          />
        </div>
      </header>
      <div className="activity-tabs-row">
        <div
          className="activity-filters"
          role="tablist"
          aria-label="Activity filters"
        >
          {filters.map(([value, label]) => (
            <button
              key={value}
              role="tab"
              aria-selected={filter === value}
              onClick={() => setFilter(value)}
            >
              {label}
            </button>
          ))}
        </div>
        {available.length ? (
          <div className="activity-plus" ref={plus}>
            <button
              type="button"
              aria-label="Add a tab"
              aria-haspopup="menu"
              aria-expanded={adding}
              onClick={() => setAdding(!adding)}
            >
              +
            </button>
            {adding ? (
              <ul role="menu" aria-label="Add a tab">
                {available.map(([id, label]) => (
                  <li key={id} role="none">
                    <button
                      role="menuitem"
                      type="button"
                      onClick={() => addTab(id)}
                    >
                      {label}
                    </button>
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        ) : null}
      </div>
      <div className="activity-toolbar" role="toolbar" aria-label={tabName}>
        <input
          type="checkbox"
          aria-label="Select all"
          checked={allPicked}
          disabled={!shown.length}
          onChange={() => (allPicked ? unselect() : choose(shown))}
        />
        <MenuButton
          label="▾"
          ariaLabel="Select options"
          items={[
            { label: "Select all", run: () => choose(shown) },
            {
              label: "Select reads",
              run: () => choose(shown.filter((item) => !item.unread)),
            },
            {
              label: "Select unreads",
              run: () => choose(shown.filter((item) => item.unread)),
            },
            {
              label: "Custom select",
              run: () => {
                setSelected(new Set());
                setSelecting(true);
              },
            },
          ]}
        />
        {picked.length ? (
          <>
            <button
              type="button"
              onClick={() =>
                void act(
                  () => markActivity(picked, true),
                  `Marked ${picked.length} as read.`,
                ).then(unselect)
              }
            >
              Mark selected as read
            </button>
            <button
              type="button"
              onClick={() =>
                void act(
                  () => clearActivity(picked),
                  `Cleared ${picked.length} ${picked.length === 1 ? "item" : "items"}.`,
                ).then(unselect)
              }
            >
              Clear selected
            </button>
          </>
        ) : (
          <>
            <label className="activity-toggle">
              <input
                type="checkbox"
                role="switch"
                aria-checked={unreadsOnly}
                checked={unreadsOnly}
                onChange={(event) => setUnreadsOnly(event.target.checked)}
              />
              Unreads
            </label>
            <button
              type="button"
              aria-label={filterCount ? `Filters (${filterCount})` : "Filters"}
              onClick={() => setFiltering(true)}
            >
              Filters{filterCount ? ` (${filterCount})` : ""}
            </button>
            <input
              type="search"
              aria-label="Search activity"
              placeholder="Search activity"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </>
        )}
        {selecting && !picked.length ? (
          <button type="button" onClick={unselect}>
            Cancel
          </button>
        ) : null}
      </div>
      {filtering ? (
        <FilterDialog
          chosen={chosen}
          cleared={withCleared}
          onChange={(next, cleared) => {
            setChosen(next);
            setWithCleared(cleared);
          }}
          onClose={() => setFiltering(false)}
        />
      ) : null}
      {notice ? (
        <p className="activity-notice" role="status">
          {notice}
        </p>
      ) : null}
      {error ? <p role="alert">{error}</p> : null}
      {!items && !error ? <p role="status">Loading activity…</p> : null}
      {items && !shown.length ? (
        <p>
          {unreadsOnly && items.length
            ? "You’re all caught up."
            : needle && items.length
              ? "No activity matches your search."
              : "Nothing here yet."}
        </p>
      ) : null}
      <ul className="activity-list" aria-label="Activity">
        {shown.map((item) => {
          const key = keyOf(item);
          const checking = selecting || picked.length > 0;
          return (
            <li
              key={key}
              className={
                checking ? "activity-row is-selecting" : "activity-row"
              }
            >
              {checking ? (
                <input
                  type="checkbox"
                  className="activity-select"
                  aria-label={`Select: ${summary(item)}`}
                  checked={selected.has(key)}
                  onChange={() => {
                    const next = new Set(selected);
                    if (next.has(key)) next.delete(key);
                    else next.add(key);
                    setSelected(next);
                  }}
                />
              ) : null}
              <button
                className={
                  item.unread ? "activity-item is-unread" : "activity-item"
                }
                aria-label={`${item.unread ? "Unread. " : ""}${item.cleared ? "Cleared. " : ""}${summary(item)}: ${plain(item.text)}`}
                onClick={() => open(item)}
              >
                <span className="activity-kind">
                  {item.kind === "reaction"
                    ? `${emojify(`:${item.reaction}:`)} Reaction`
                    : kindLabel[item.kind]}{" "}
                  in {place(item.channel)}
                  {item.thread_ts && item.kind !== "thread_reply"
                    ? " (thread)"
                    : ""}
                  {item.cleared ? " · Cleared" : ""}
                </span>
                <strong>
                  {item.kind === "reaction"
                    ? `${userName(item.user)} reacted to your message`
                    : userName(item.user)}
                </strong>
                {!dense ? (
                  <span className="activity-text">{plain(item.text)}</span>
                ) : null}
                <time>
                  {timeFormat.format(
                    new Date(Number(item.ts.split(".")[0]) * 1000),
                  )}
                </time>
              </button>
              <div
                className="activity-hover"
                role="group"
                aria-label={`Actions: ${summary(item)}`}
              >
                <button
                  type="button"
                  className="activity-mark"
                  title={item.unread ? "Mark as read" : "Mark as unread"}
                  onClick={() =>
                    void act(() => markActivity([item], item.unread))
                  }
                >
                  {item.unread ? "Mark as read" : "Mark as unread"}
                </button>
                {item.cleared ? (
                  <button
                    type="button"
                    onClick={() =>
                      void act(
                        () => clearActivity([item], false),
                        "Item restored.",
                      )
                    }
                  >
                    Restore
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() =>
                      void act(() => clearActivity([item]), "Item cleared.")
                    }
                  >
                    Clear
                  </button>
                )}
                <MenuButton
                  label="⋯"
                  ariaLabel="More actions"
                  items={moreItems(item)}
                />
              </div>
              {customFor === key ? (
                <form
                  className="remind-custom"
                  onSubmit={(event) => {
                    event.preventDefault();
                    setCustomFor(null);
                    remind(item, custom.trim(), custom.trim());
                    setCustom("");
                  }}
                >
                  <input
                    autoFocus
                    aria-label="Reminder time"
                    placeholder="e.g. in 2 hours, tomorrow, friday at 3pm"
                    value={custom}
                    onChange={(event) => setCustom(event.target.value)}
                  />
                  <button type="submit" disabled={!custom.trim()}>
                    Set reminder
                  </button>
                  <button type="button" onClick={() => setCustomFor(null)}>
                    Cancel
                  </button>
                </form>
              ) : null}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

import { useEffect, useRef, useState } from "react";
import { formatShortDateTime, personName } from "./identity-display";
import {
  addReminder,
  completeReminder,
  deleteReminder,
  getPermalink,
  addTodo,
  cleanupTodos,
  loadPins,
  loadReminderRows,
  loadSaved,
  loadTodos,
  rescheduleReminder,
  setSaved,
  setSavedCompleted,
  setTodoKind,
  updateTodo,
  type ReminderRow,
  type TodoCleanup,
  type TodoEntry,
  type BootstrapUser,
  type Channel,
  type PinEntry,
  type SavedEntry,
  type SavedState,
  type User,
  type Workspace,
} from "./api";
import "./later.css";
import { plainText, type RichBlocks } from "./rich-text";
import { emojify } from "./emoji";
import { reminderPresets, writeClipboard } from "./MessageMenu";

const when = (seconds: number) => formatShortDateTime(new Date(seconds * 1000));
function nameOf(users: (User | BootstrapUser)[], id: string) {
  return personName(users.find((item) => item.id === id) as never) || id;
}
function plain(
  text: string,
  users: (User | BootstrapUser)[],
  blocks?: RichBlocks | null,
  channels: Channel[] = [],
) {
  if (blocks?.length)
    return plainText(blocks, {
      user: (id) => `@${nameOf(users, id)}`,
      channel: (id) =>
        `#${channels.find((item) => item.id === id)?.name ?? id}`,
    });
  return emojify(
    text
      .replace(/<@([A-Z0-9]+)>/g, (_, id: string) => `@${nameOf(users, id)}`)
      .replace(/<!(here|channel|everyone)>/g, "@$1")
      .replace(/<([^|>]+)\|([^>]+)>/g, "$2"),
  );
}

// Parity batch 6 (F2/F3): "Add to-do" items live in the To-dos rail view
// (?view=todos; the old ?view=later is an alias) and "Add to saved" items in
// the sidebar's Saved view (?view=saved). Both are saved items (stars) of a
// different kind; see /ui/saved?kind=todo|saved.
type SortKey = "newest" | "oldest" | "message";
const sorts: [SortKey, string][] = [
  ["newest", "Newest added"],
  ["oldest", "Oldest added"],
  ["message", "Message date"],
];
type MenuItem = {
  label: string;
  run(): void;
  disabled?: boolean;
  items?: MenuItem[];
};

/** Click-to-open menu used for Clean up ▸, Add reminder ▸ and More ▸ (items may have a ▸ submenu). */
export function MenuButton({
  label,
  ariaLabel,
  items,
}: {
  label: string;
  ariaLabel?: string;
  items: MenuItem[];
}) {
  const [open, setOpen] = useState(false);
  const [sub, setSub] = useState<string | null>(null);
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  const render = (list: MenuItem[], name: string) => (
    <ul role="menu" className="later-menu-list" aria-label={name}>
      {list.map((item) => (
        <li
          key={item.label}
          role="none"
          className={item.items ? "later-submenu" : undefined}
        >
          <button
            role="menuitem"
            type="button"
            disabled={item.disabled}
            aria-haspopup={item.items ? "menu" : undefined}
            aria-expanded={item.items ? sub === item.label : undefined}
            onMouseEnter={() => item.items && setSub(item.label)}
            onClick={() => {
              if (item.items)
                return setSub(sub === item.label ? null : item.label);
              setOpen(false);
              setSub(null);
              item.run();
            }}
          >
            {item.label}
            {item.items ? <span aria-hidden="true"> ▸</span> : null}
          </button>
          {item.items && sub === item.label
            ? render(item.items, item.label)
            : null}
        </li>
      ))}
    </ul>
  );
  return (
    <div
      className="later-menu"
      ref={root}
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.stopPropagation();
          setOpen(false);
        }
      }}
    >
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={ariaLabel}
        onClick={() => {
          setOpen(!open);
          setSub(null);
        }}
      >
        {label}
      </button>
      {open ? render(items, ariaLabel ?? label) : null}
    </div>
  );
}

type Choice = { label: string; checked: boolean; toggle(): void };
/** B4 (AT5): a menu of checkboxes or radios that stays open while choosing. */
export function ChoiceMenu({
  label,
  ariaLabel,
  radio,
  choices,
}: {
  label: string;
  ariaLabel: string;
  radio?: boolean;
  choices: Choice[];
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  return (
    <div
      className="later-menu"
      ref={root}
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.stopPropagation();
          setOpen(false);
        }
      }}
    >
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={ariaLabel}
        onClick={() => setOpen(!open)}
      >
        {label}
      </button>
      {open ? (
        <ul role="menu" className="later-menu-list" aria-label={label}>
          {choices.map((choice) => (
            <li key={choice.label} role="none">
              <button
                role={radio ? "menuitemradio" : "menuitemcheckbox"}
                aria-checked={choice.checked}
                type="button"
                onClick={() => {
                  choice.toggle();
                  if (radio) setOpen(false);
                }}
              >
                <span className="later-check" aria-hidden="true">
                  {choice.checked ? (radio ? "●" : "☑") : radio ? "○" : "☐"}
                </span>{" "}
                {choice.label}
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

/** "https://…/archives/C123/p1793440800000100" → channel + ts. */
export function parseMessageLink(
  value: string,
): { channel: string; ts: string } | null {
  const match = value.match(/archives\/([A-Z0-9]+)\/p(\d{16})/);
  return match
    ? {
        channel: match[1],
        ts: `${match[2].slice(0, 10)}.${match[2].slice(10)}`,
      }
    : null;
}

function placeOf(workspace: Workspace, id: string) {
  const channel = workspace.channels.find((item) => item.id === id);
  if (!channel) return "a conversation";
  if (channel.is_im || channel.is_mpim)
    return (
      (channel.members ?? [])
        .filter((m) => m !== workspace.userId)
        .map((m) => nameOf(workspace.users, m))
        .join(", ") || "yourself"
    );
  return `#${channel.name}`;
}

/** Shared list state, filter, sort and row actions of the To-dos and Saved views. */
function useSavedList(
  kind: "todo" | "saved",
  state: SavedState | "all" | null,
  workspace: Workspace,
) {
  const [items, setItems] = useState<SavedEntry[]>();
  const [counts, setCounts] = useState<Record<SavedState, number>>();
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [filter, setFilter] = useState("");
  const [conversation, setConversation] = useState("");
  const [sort, setSort] = useState<SortKey>("newest");
  const [customFor, setCustomFor] = useState<string | null>(null);
  useEffect(() => {
    const onChange = () => setRefresh((value) => value + 1);
    window.addEventListener("chatter:reminders", onChange);
    return () => window.removeEventListener("chatter:reminders", onChange);
  }, []);
  useEffect(() => {
    if (!state) return;
    const abort = new AbortController();
    loadSaved(state, abort.signal, kind)
      .then((value) => {
        setItems(value.items);
        setCounts(value.counts);
        setError("");
      })
      .catch((reason: unknown) => {
        if (!abort.signal.aborted)
          setError(reason instanceof Error ? reason.message : "Unavailable.");
      });
    return () => abort.abort();
  }, [kind, state, refresh]);
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(""), 5000);
    return () => clearTimeout(timer);
  }, [notice]);
  async function act(
    action: Promise<unknown> | (() => Promise<unknown>),
    done = "",
  ) {
    try {
      await (typeof action === "function" ? action() : action);
      setError("");
      if (done) setNotice(done);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Action failed.");
    }
    // The sidebar's Saved entry and count follow saved-state changes.
    window.dispatchEvent(new CustomEvent("chatter:saved"));
    setRefresh((value) => value + 1);
  }
  const needle = filter.trim().toLowerCase();
  const shown = (items ?? [])
    .filter((item) => !conversation || item.channel === conversation)
    .filter(
      (item) =>
        !needle ||
        `${nameOf(workspace.users, item.user)} ${placeOf(workspace, item.channel)} ${plain(item.text, workspace.users, item.blocks, workspace.channels)}`
          .toLowerCase()
          .includes(needle),
    )
    .sort((a, b) =>
      sort === "message"
        ? Number(b.ts) - Number(a.ts)
        : sort === "oldest"
          ? a.date_saved - b.date_saved
          : b.date_saved - a.date_saved,
    );
  const conversations = [...new Set((items ?? []).map((item) => item.channel))];
  function remind(item: SavedEntry, time: string, label: string) {
    void act(async () => {
      await addReminder("this message", time, {
        channel: item.channel,
        ts: item.ts,
      });
      window.dispatchEvent(new CustomEvent("chatter:reminders"));
    }, `Reminder set ${label.toLowerCase()}.`);
  }
  function reminderItems(item: SavedEntry): MenuItem[] {
    return [
      ...reminderPresets.map(([label, time]) => ({
        label,
        run: () => remind(item, time, label),
      })),
      {
        label: "Custom…",
        run: () => setCustomFor(`${item.channel}:${item.ts}`),
      },
    ];
  }
  function copyLink(item: SavedEntry) {
    void act(
      async () => writeClipboard(await getPermalink(item.channel, item.ts)),
      "Link copied to clipboard.",
    );
  }
  const toolbar = (label: string) => (
    <div
      className="later-toolbar"
      role="toolbar"
      aria-label={`${label} filters`}
    >
      <input
        type="search"
        aria-label={`Filter ${label.toLowerCase()}`}
        placeholder="Filter"
        value={filter}
        onChange={(event) => setFilter(event.target.value)}
      />
      <label>
        In{" "}
        <select
          aria-label="Filter by conversation"
          value={conversation}
          onChange={(event) => setConversation(event.target.value)}
        >
          <option value="">All conversations</option>
          {conversations.map((id) => (
            <option key={id} value={id}>
              {placeOf(workspace, id)}
            </option>
          ))}
        </select>
      </label>
      <label>
        Sort{" "}
        <select
          aria-label="Sort"
          value={sort}
          onChange={(event) => setSort(event.target.value as SortKey)}
        >
          {sorts.map(([value, text]) => (
            <option key={value} value={value}>
              {text}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
  return {
    items,
    counts,
    error,
    notice,
    setNotice,
    shown,
    act,
    reminderItems,
    copyLink,
    toolbar,
    customFor,
    setCustomFor,
    remind,
    refresh: () => setRefresh((value) => value + 1),
  };
}
type SavedList = ReturnType<typeof useSavedList>;

function SavedRows({
  list,
  workspace,
  label,
  onOpen,
  actions,
  noun = "Saved message",
}: {
  list: SavedList;
  workspace: Workspace;
  label: string;
  onOpen(channel: string, thread: string | undefined, ts: string): void;
  actions(item: SavedEntry): { primary: MenuItem[]; more: MenuItem[] };
  noun?: string;
}) {
  const [custom, setCustom] = useState("");
  return (
    <ul className="activity-list" aria-label={label}>
      {list.shown.map((item) => {
        const key = `${item.channel}:${item.ts}`;
        const text = plain(
          item.text,
          workspace.users,
          item.blocks,
          workspace.channels,
        );
        const { primary, more } = actions(item);
        return (
          <li key={key} className="later-row">
            {item.unavailable ? (
              <div className="activity-item later-unavailable">
                <span className="activity-kind">Unavailable</span>
                <span className="activity-text">
                  This message was deleted or you no longer have access to it.
                </span>
              </div>
            ) : (
              <button
                className="activity-item"
                aria-label={`${noun} from ${nameOf(workspace.users, item.user)} in ${placeOf(workspace, item.channel)}: ${text}`}
                onClick={() =>
                  onOpen(item.channel, item.thread_ts ?? undefined, item.ts)
                }
              >
                <span className="activity-kind">
                  {placeOf(workspace, item.channel)}
                  {item.thread_ts ? " (thread)" : ""}
                </span>
                <strong>{nameOf(workspace.users, item.user)}</strong>
                <span className="activity-text">{text}</span>
                <time>{when(Number(item.ts.split(".")[0]))}</time>
              </button>
            )}
            <div className="later-actions" aria-label="Item actions">
              {primary.map((action) => (
                <button
                  key={action.label}
                  type="button"
                  disabled={action.disabled}
                  onClick={action.run}
                >
                  {action.label}
                </button>
              ))}
              {!item.unavailable ? (
                <MenuButton
                  label="Add reminder ▸"
                  ariaLabel="Add reminder"
                  items={list.reminderItems(item)}
                />
              ) : null}
              <MenuButton
                label="More ▸"
                ariaLabel="More actions"
                items={more}
              />
            </div>
            {list.customFor === key ? (
              <form
                className="remind-custom"
                onSubmit={(event) => {
                  event.preventDefault();
                  list.setCustomFor(null);
                  list.remind(item, custom.trim(), custom.trim());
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
                <button type="button" onClick={() => list.setCustomFor(null)}>
                  Cancel
                </button>
              </form>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}

/** The To-do dialog's "Add reminder" choice: a preset/custom time and its label. */
type ReminderChoice = { time: string; label: string } | null;

/** B4 (AT1): To-dos › Add To-do → dialog "To-do" (free text + optional reminder). */
function AddTodoDialog({
  onClose,
  onAdd,
}: {
  onClose(): void;
  onAdd(text: string, reminder: ReminderChoice): Promise<void>;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [text, setText] = useState("");
  const [reminder, setReminder] = useState<ReminderChoice>(null);
  const [custom, setCustom] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  async function submit() {
    if (!text.trim() || busy) return;
    setBusy(true);
    try {
      await onAdd(text.trim(), reminder);
      onClose();
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : "Could not add the to-do.",
      );
      setBusy(false);
    }
  }
  return (
    <dialog
      ref={dialog}
      className="todo-dialog"
      aria-label="Reminder"
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <header>
        <h2>To-do</h2>
        <button type="button" aria-label="Close" onClick={onClose}>
          ×
        </button>
      </header>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
      >
        <textarea
          autoFocus
          aria-label="What's on your to-do list?"
          placeholder="What's on your to-do list?"
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              void submit();
            }
          }}
        />
        {custom !== null ? (
          <div className="remind-custom">
            <input
              aria-label="Reminder time"
              placeholder="e.g. in 2 hours, tomorrow, friday at 3pm"
              value={custom}
              onChange={(event) => setCustom(event.target.value)}
            />
            <button
              type="button"
              disabled={!custom.trim()}
              onClick={() => {
                setReminder({ time: custom.trim(), label: custom.trim() });
                setCustom(null);
              }}
            >
              Set
            </button>
            <button type="button" onClick={() => setCustom(null)}>
              Cancel
            </button>
          </div>
        ) : null}
        {error ? <p role="alert">{error}</p> : null}
        <footer>
          <MenuButton
            label={reminder ? `${reminder.label} ▾` : "Add reminder ▾"}
            ariaLabel="Add reminder"
            items={[
              ...reminderPresets.map(([label, time]) => ({
                label,
                run: () => setReminder({ time, label }),
              })),
              { label: "Custom…", run: () => setCustom("") },
              ...(reminder
                ? [{ label: "Remove reminder", run: () => setReminder(null) }]
                : []),
            ]}
          />
          <button
            type="submit"
            className="later-primary"
            aria-label="Add to-do"
            disabled={!text.trim() || busy}
          >
            Add
          </button>
        </footer>
      </form>
    </dialog>
  );
}

type TodoFilter = "in_progress" | "completed" | "overdue" | "upcoming" | "none";
const todoFilters: [TodoFilter, string][] = [
  ["in_progress", "In-progress"],
  ["completed", "Completed"],
  ["overdue", "Overdue to-dos"],
  ["upcoming", "Upcoming reminders"],
  ["none", "No reminder scheduled"],
];
type TodoSort = "due" | "earliest" | "latest";
const todoSorts: [TodoSort, string][] = [
  ["due", "Due date"],
  ["earliest", "Earliest date created"],
  ["latest", "Latest date created"],
];
function matches(item: TodoEntry, filter: TodoFilter) {
  if (filter === "in_progress") return !item.completed;
  if (filter === "completed") return !!item.completed;
  if (filter === "overdue") return item.overdue;
  if (filter === "upcoming")
    return item.due > 0 && !item.overdue && !item.completed;
  return item.due === 0;
}

/** Batch 6 (F2) + B4 (AT1/AT4/AT5/AT6): the "To-dos" rail view and its Reminders tab. */
export function TodosView({
  workspace,
  onOpen,
}: {
  workspace: Workspace;
  onOpen(channel: string, thread: string | undefined, ts: string): void;
}) {
  const [tab, setTab] = useState<"todos" | "reminders">(() =>
    new URLSearchParams(window.location.search).get("tab") === "reminders"
      ? "reminders"
      : "todos",
  );
  const [items, setItems] = useState<TodoEntry[]>();
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [reminders, setReminders] = useState<ReminderRow[]>();
  const [refresh, setRefresh] = useState(0);
  const [editing, setEditing] = useState<string | null>(null);
  const [newTime, setNewTime] = useState("");
  const [adding, setAdding] = useState(false);
  const [filters, setFilters] = useState<TodoFilter[]>([]);
  const [sort, setSort] = useState<TodoSort>("due");
  const [customFor, setCustomFor] = useState<string | null>(null);
  const [custom, setCustom] = useState("");
  useEffect(() => {
    const onChange = () => setRefresh((value) => value + 1);
    window.addEventListener("chatter:reminders", onChange);
    window.addEventListener("chatter:saved", onChange);
    return () => {
      window.removeEventListener("chatter:reminders", onChange);
      window.removeEventListener("chatter:saved", onChange);
    };
  }, []);
  useEffect(() => {
    const abort = new AbortController();
    const load =
      tab === "reminders"
        ? loadReminderRows(abort.signal).then(setReminders)
        : loadTodos(abort.signal).then(setItems);
    load
      .then(() => setError(""))
      .catch((reason: unknown) => {
        if (!abort.signal.aborted)
          setError(reason instanceof Error ? reason.message : "Unavailable.");
      });
    return () => abort.abort();
  }, [tab, refresh]);
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(""), 5000);
    return () => clearTimeout(timer);
  }, [notice]);
  async function act(
    action: Promise<unknown> | (() => Promise<unknown>),
    done = "",
  ) {
    try {
      await (typeof action === "function" ? action() : action);
      setError("");
      if (done) setNotice(done);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Action failed.");
    }
    window.dispatchEvent(new CustomEvent("chatter:saved"));
  }
  function selectTab(value: "todos" | "reminders") {
    setTab(value);
    setEditing(null);
    const url = new URL(window.location.href);
    url.searchParams.set("tab", value);
    window.history.replaceState(null, "", url);
  }
  const cleanup = (action: TodoCleanup, scope: string, done: string) => () =>
    void act(async () => {
      const changed = await cleanupTodos(action, scope);
      if (action === "move_to_saved" || action === "clear")
        window.dispatchEvent(new CustomEvent("chatter:saved"));
      setNotice(
        changed ? done.replace("N", String(changed)) : "No to-dos matched.",
      );
    });
  function remind(item: TodoEntry, time: string, label: string) {
    void act(async () => {
      await addReminder("this message", time, {
        channel: item.channel,
        ts: item.ts,
      });
      window.dispatchEvent(new CustomEvent("chatter:reminders"));
    }, `Reminder set ${label.toLowerCase()}.`);
  }
  const shown = (items ?? [])
    .filter(
      (item) =>
        !filters.length || filters.some((filter) => matches(item, filter)),
    )
    .sort((a, b) => {
      if (sort === "earliest") return a.date_saved - b.date_saved;
      if (sort === "latest") return b.date_saved - a.date_saved;
      // Due date: scheduled reminders first (soonest first), then newest created.
      if (!!a.due !== !!b.due) return a.due ? -1 : 1;
      return a.due && b.due ? a.due - b.due : b.date_saved - a.date_saved;
    });
  const toggleFilter = (filter: TodoFilter) =>
    setFilters((old) =>
      old.includes(filter) ? old.filter((x) => x !== filter) : [...old, filter],
    );
  const filterLabel = filters.length
    ? `Filter: ${filters.length} selected`
    : "Filter: no filters selected";
  return (
    <div className="people-view activity-view later-view todos-view">
      <header className="later-header">
        <h1>To-dos</h1>
        <div
          className="later-toolbar-actions"
          role="toolbar"
          aria-label="Actions"
        >
          <button
            type="button"
            className="later-primary"
            onClick={() => setAdding(true)}
          >
            Add To-do
          </button>
          <MenuButton
            label="Clean up ▾"
            ariaLabel="Clean up"
            items={[
              {
                label: "Move to-dos to Saved",
                run: () => {},
                items: [
                  {
                    label: "Last 3 days",
                    run: cleanup(
                      "move_to_saved",
                      "3",
                      "Moved N to-dos to Saved.",
                    ),
                  },
                  {
                    label: "Last 7 days",
                    run: cleanup(
                      "move_to_saved",
                      "7",
                      "Moved N to-dos to Saved.",
                    ),
                  },
                  {
                    label: "Last 15 days",
                    run: cleanup(
                      "move_to_saved",
                      "15",
                      "Moved N to-dos to Saved.",
                    ),
                  },
                  {
                    label: "All",
                    run: cleanup(
                      "move_to_saved",
                      "all",
                      "Moved N to-dos to Saved.",
                    ),
                  },
                ],
              },
              {
                label: "Complete to-dos",
                run: () => {},
                items: [
                  {
                    label: "All",
                    run: cleanup("complete", "all", "Completed N to-dos."),
                  },
                  {
                    label: "Only overdue",
                    run: cleanup("complete", "overdue", "Completed N to-dos."),
                  },
                  {
                    label: "Only overdue by 30+ days",
                    run: cleanup(
                      "complete",
                      "overdue_30",
                      "Completed N to-dos.",
                    ),
                  },
                ],
              },
              {
                label: "Clear to-dos",
                run: () => {},
                items: [
                  {
                    label: "All",
                    run: cleanup("clear", "all", "Cleared N to-dos."),
                  },
                  {
                    label: "Only in-progress",
                    run: cleanup("clear", "in_progress", "Cleared N to-dos."),
                  },
                  {
                    label: "Only completed",
                    run: cleanup("clear", "completed", "Cleared N to-dos."),
                  },
                ],
              },
              {
                label: "Remove deleted messages",
                run: cleanup(
                  "remove_deleted",
                  "all",
                  "Removed N deleted messages.",
                ),
              },
            ]}
          />
        </div>
      </header>
      {adding ? (
        <AddTodoDialog
          onClose={() => setAdding(false)}
          onAdd={async (text, reminder) => {
            await addTodo(text, reminder?.time);
            if (reminder)
              window.dispatchEvent(new CustomEvent("chatter:reminders"));
            setNotice(
              reminder
                ? `To-do added. Reminder set ${reminder.label.toLowerCase()}.`
                : "To-do added.",
            );
            setRefresh((value) => value + 1);
          }}
        />
      ) : null}
      <div className="activity-filters" role="tablist" aria-label="To-do tabs">
        <button
          role="tab"
          aria-selected={tab === "todos"}
          onClick={() => selectTab("todos")}
        >
          To-dos
          {items ? ` (${items.filter((item) => !item.completed).length})` : ""}
        </button>
        <button
          role="tab"
          aria-selected={tab === "reminders"}
          onClick={() => selectTab("reminders")}
        >
          Reminders
        </button>
      </div>
      {notice ? (
        <p className="later-notice" role="status">
          {notice}
        </p>
      ) : null}
      {error ? <p role="alert">{error}</p> : null}
      {tab === "todos" ? (
        <>
          <div
            className="later-toolbar"
            role="toolbar"
            aria-label="Filter and sort"
          >
            <ChoiceMenu
              label="Filter"
              ariaLabel={filterLabel}
              choices={[
                {
                  label: "Select all",
                  checked: filters.length === todoFilters.length,
                  toggle: () =>
                    setFilters(
                      filters.length === todoFilters.length
                        ? []
                        : todoFilters.map(([id]) => id),
                    ),
                },
                ...todoFilters.map(([id, label]) => ({
                  label,
                  checked: filters.includes(id),
                  toggle: () => toggleFilter(id),
                })),
              ]}
            />
            <ChoiceMenu
              label="Sort"
              ariaLabel={`Sort: ${todoSorts.find(([id]) => id === sort)?.[1]}`}
              radio
              choices={todoSorts.map(([id, label]) => ({
                label,
                checked: sort === id,
                toggle: () => setSort(id),
              }))}
            />
          </div>
          {items && !items.length ? (
            <div className="later-empty saved-empty">
              <strong>No to-dos yet</strong>
              <p>Add a to-do from any message, or write your own.</p>
              <button
                type="button"
                className="later-primary"
                onClick={() => setAdding(true)}
              >
                Add To-do
              </button>
            </div>
          ) : items?.length && !shown.length ? (
            <p className="later-empty">No to-dos match your filters.</p>
          ) : null}
          <ul className="activity-list" aria-label="To-dos">
            {shown.map((item) => {
              const key = item.id ?? `${item.channel}:${item.ts}`;
              const text = item.id
                ? item.text
                : plain(
                    item.text,
                    workspace.users,
                    item.blocks,
                    workspace.channels,
                  );
              const due = item.due ? (
                <span
                  className={
                    item.overdue ? "later-due is-overdue" : "later-due"
                  }
                >
                  {item.overdue ? "Overdue · " : "Due "}
                  {when(item.due)}
                </span>
              ) : null;
              const complete = {
                label: item.completed ? "Mark incomplete" : "Mark complete",
                run: () =>
                  void act(
                    async () => {
                      await (item.id
                        ? updateTodo(item.id, { completed: !item.completed })
                        : setSavedCompleted(
                            item.channel,
                            item.ts,
                            !item.completed,
                          ));
                      setRefresh((value) => value + 1);
                    },
                    item.completed
                      ? "To-do moved to In progress."
                      : "To-do completed.",
                  ),
              };
              const clear = {
                label: "Clear",
                run: () =>
                  void act(async () => {
                    await (item.id
                      ? updateTodo(item.id, { clear: true })
                      : setSaved(item.channel, item.ts, false));
                    setRefresh((value) => value + 1);
                  }, "To-do cleared."),
              };
              return (
                <li
                  key={key}
                  className={
                    item.completed ? "later-row is-completed" : "later-row"
                  }
                >
                  {item.id ? (
                    <div
                      className="activity-item later-note"
                      aria-label={`To-do: ${text}`}
                    >
                      <span className="activity-kind">
                        {item.completed ? "Completed" : "To-do"}
                      </span>
                      <strong className="activity-text">{text}</strong>
                      {due}
                    </div>
                  ) : item.unavailable ? (
                    <div className="activity-item later-unavailable">
                      <span className="activity-kind">Unavailable</span>
                      <span className="activity-text">
                        This message was deleted or you no longer have access to
                        it.
                      </span>
                    </div>
                  ) : (
                    <button
                      className="activity-item"
                      aria-label={`To-do from ${nameOf(workspace.users, item.user)} in ${placeOf(workspace, item.channel)}: ${text}`}
                      onClick={() =>
                        onOpen(
                          item.channel,
                          item.thread_ts ?? undefined,
                          item.ts,
                        )
                      }
                    >
                      <span className="activity-kind">
                        {item.completed ? "Completed · " : ""}
                        {placeOf(workspace, item.channel)}
                        {item.thread_ts ? " (thread)" : ""}
                      </span>
                      <strong>{nameOf(workspace.users, item.user)}</strong>
                      <span className="activity-text">{text}</span>
                      {due ?? (
                        <time>{when(Number(item.ts.split(".")[0]))}</time>
                      )}
                    </button>
                  )}
                  <div className="later-actions" aria-label="Item actions">
                    <button type="button" onClick={complete.run}>
                      {complete.label}
                    </button>
                    <button type="button" onClick={clear.run}>
                      {clear.label}
                    </button>
                    {!item.id && !item.unavailable ? (
                      <MenuButton
                        label="Add reminder ▸"
                        ariaLabel="Add reminder"
                        items={[
                          ...reminderPresets.map(([label, time]) => ({
                            label,
                            run: () => remind(item, time, label),
                          })),
                          { label: "Custom…", run: () => setCustomFor(key) },
                        ]}
                      />
                    ) : null}
                    {!item.id ? (
                      <MenuButton
                        label="More ▸"
                        ariaLabel="More actions"
                        items={[
                          {
                            label: "Open in conversation",
                            disabled: item.unavailable,
                            run: () =>
                              onOpen(
                                item.channel,
                                item.thread_ts ?? undefined,
                                item.ts,
                              ),
                          },
                          {
                            label: "Copy link",
                            disabled: item.unavailable,
                            run: () =>
                              void act(
                                async () =>
                                  writeClipboard(
                                    await getPermalink(item.channel, item.ts),
                                  ),
                                "Link copied to clipboard.",
                              ),
                          },
                          {
                            label: "Move to Saved",
                            run: () =>
                              void act(async () => {
                                await setTodoKind(item.channel, item.ts, false);
                                setRefresh((value) => value + 1);
                              }, "Moved to Saved."),
                          },
                        ]}
                      />
                    ) : null}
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
        </>
      ) : (
        <>
          {reminders && !reminders.length ? (
            <p className="later-empty">
              No reminders. Use “Remind me about this” on any message.
            </p>
          ) : null}
          <ul className="activity-list" aria-label="Reminders">
            {reminders?.map((item) => {
              // B4 (AT6): a message reminder shows the message itself, not "this message".
              const message = item.message;
              const label = message
                ? message.unavailable
                  ? "This message was deleted or you no longer have access to it."
                  : `${nameOf(workspace.users, message.user)}: ${plain(message.text, workspace.users)}`
                : item.text;
              return (
                <li key={item.id} className="later-row">
                  <div className="activity-item later-reminder">
                    <span className="activity-kind">
                      {item.complete_ts ? "Completed" : "Due"} {when(item.time)}
                      {item.channel
                        ? ` · ${placeOf(workspace, item.channel)}`
                        : ""}
                    </span>
                    {item.channel && item.ts && !message?.unavailable ? (
                      <button
                        className="later-link"
                        onClick={() =>
                          onOpen(item.channel!, undefined, item.ts!)
                        }
                      >
                        {label}
                      </button>
                    ) : (
                      <strong>{label}</strong>
                    )}
                  </div>
                  <div className="later-actions">
                    {!item.complete_ts ? (
                      <button
                        onClick={() =>
                          void act(async () => {
                            await completeReminder(item.id);
                            setRefresh((value) => value + 1);
                          })
                        }
                      >
                        Mark complete
                      </button>
                    ) : null}
                    <button
                      onClick={() => {
                        setEditing(editing === item.id ? null : item.id);
                        setNewTime("");
                      }}
                    >
                      Reschedule
                    </button>
                    <button
                      onClick={() =>
                        void act(async () => {
                          await deleteReminder(item.id);
                          setRefresh((value) => value + 1);
                        })
                      }
                    >
                      Delete
                    </button>
                  </div>
                  {editing === item.id ? (
                    <form
                      className="remind-custom"
                      onSubmit={(event) => {
                        event.preventDefault();
                        setEditing(null);
                        void act(async () => {
                          await rescheduleReminder(item.id, newTime);
                          setRefresh((value) => value + 1);
                        });
                      }}
                    >
                      <input
                        autoFocus
                        aria-label="New reminder time"
                        placeholder="e.g. in 1 hour, tomorrow, at 3pm"
                        value={newTime}
                        onChange={(event) => setNewTime(event.target.value)}
                      />
                      <button type="submit" disabled={!newTime.trim()}>
                        Save
                      </button>
                    </form>
                  ) : null}
                </li>
              );
            })}
          </ul>
        </>
      )}
    </div>
  );
}

/** Old name for the To-dos view (?view=later is an alias of ?view=todos). */
export const LaterView = TodosView;

/** Batch 6 (F3): the sidebar "Saved" view: items from "Add to saved". */
export function SavedView({
  workspace,
  onOpen,
}: {
  workspace: Workspace;
  onOpen(channel: string, thread: string | undefined, ts: string): void;
}) {
  const list = useSavedList("saved", "all", workspace);
  return (
    <div className="people-view activity-view later-view saved-view">
      <header className="later-header">
        <h1>Saved</h1>
        {list.items ? (
          <span className="later-count">
            {list.items.length} {list.items.length === 1 ? "item" : "items"}
          </span>
        ) : null}
      </header>
      {list.notice ? (
        <p className="later-notice" role="status">
          {list.notice}
        </p>
      ) : null}
      {list.items?.length ? list.toolbar("Saved") : null}
      {list.error ? <p role="alert">{list.error}</p> : null}
      {list.items && !list.items.length ? (
        <div className="later-empty saved-empty">
          <strong>Nothing saved yet</strong>
          <p>Use “Add to saved” (⇧⌘S) on any message to keep it here.</p>
        </div>
      ) : list.items?.length && !list.shown.length ? (
        <p className="later-empty">No saved items match your filters.</p>
      ) : null}
      <SavedRows
        list={list}
        workspace={workspace}
        label="Saved items"
        onOpen={onOpen}
        actions={(item) => ({
          primary: [
            {
              label: "Add to to-dos",
              disabled: item.unavailable,
              run: () =>
                void list.act(
                  setSavedCompleted(item.channel, item.ts, false, true),
                  "Moved to To-dos.",
                ),
            },
            {
              label: "Remove from saved",
              run: () =>
                void list.act(
                  setSaved(item.channel, item.ts, false),
                  "Removed from saved items.",
                ),
            },
          ],
          more: [
            {
              label: "Open in conversation",
              disabled: item.unavailable,
              run: () =>
                onOpen(item.channel, item.thread_ts ?? undefined, item.ts),
            },
            {
              label: "Copy link",
              disabled: item.unavailable,
              run: () => list.copyLink(item),
            },
          ],
        })}
      />
    </div>
  );
}

/** Conversation-header pinned count; opens the pin list and jumps to a pin. */
export function PinsButton({
  channel,
  users,
  currentUserId,
  onOpen,
}: {
  channel: string;
  users: (User | BootstrapUser)[];
  currentUserId: string;
  onOpen(thread: string | undefined, ts: string): void;
}) {
  const [pins, setPins] = useState<PinEntry[]>([]);
  const [open, setOpen] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const onChange = (event: Event) => {
      if ((event as CustomEvent<string>).detail === channel)
        setRefresh((value) => value + 1);
    };
    window.addEventListener("chatter:pins", onChange);
    return () => window.removeEventListener("chatter:pins", onChange);
  }, [channel]);
  useEffect(() => {
    const abort = new AbortController();
    loadPins(channel, abort.signal)
      .then(setPins)
      .catch(() => {});
    return () => abort.abort();
  }, [channel, refresh, open]);
  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  if (!pins.length && !open) return null;
  return (
    <div
      className="pins-tool"
      ref={root}
      onKeyDown={(event) => {
        if (event.key === "Escape") setOpen(false);
      }}
    >
      <button
        className="pins-count"
        aria-expanded={open}
        aria-label={`${pins.length} pinned ${pins.length === 1 ? "item" : "items"}`}
        onClick={() => setOpen(!open)}
      >
        Pinned {pins.length}
      </button>
      {open ? (
        <div className="pins-popup" role="dialog" aria-label="Pinned items">
          <h2>Pinned</h2>
          {!pins.length ? <p>Nothing is pinned.</p> : null}
          <ul>
            {pins.map((pin) => (
              <li key={pin.ts}>
                <button
                  onClick={() => {
                    setOpen(false);
                    onOpen(pin.thread_ts ?? undefined, pin.ts);
                  }}
                >
                  <strong>{nameOf(users, pin.user)}</strong>
                  <span>{plain(pin.text, users)}</span>
                  <small>
                    Pinned by{" "}
                    {pin.created_by === currentUserId
                      ? "you"
                      : nameOf(users, pin.created_by)}
                  </small>
                </button>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

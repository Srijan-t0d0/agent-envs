// Parity batch 2: Slack's message hover toolbar actions and the More actions
// menu. Reusable by any message surface (channel list, thread pane).
import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent as ReactKeyboardEvent,
  type RefObject,
} from "react";
import { createPortal } from "react-dom";
import type { LiveMessage } from "./api";
import {
  addReminder,
  getPermalink,
  loadSaved,
  loadScheduled,
  setPinned,
  setSaved,
  setSavedCompleted,
  setTodoKind,
} from "./api";
import { Icon } from "./icons";
import "./message-menu.css";

export const reminderPresets: [string, string][] = [
  ["In 30 mins", "in 30 minutes"],
  ["In 1 hour", "in 1 hour"],
  ["In 3 hours", "in 3 hours"],
  ["Tomorrow at 9:00 AM", "tomorrow at 9am"],
  ["Monday at 9:00 AM", "monday at 9am"],
];

type Notice = { text: string; action?: { label: string; run(): void } };

export async function writeClipboard(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    return;
  } catch {
    // Fall back for non-secure contexts / denied clipboard permission.
  }
  const area = document.createElement("textarea");
  area.value = text;
  area.setAttribute("readonly", "");
  area.style.position = "fixed";
  area.style.opacity = "0";
  document.body.appendChild(area);
  area.select();
  const ok = document.execCommand("copy");
  area.remove();
  if (!ok) throw new Error("Clipboard unavailable");
}

function openSavedView(view: "todos" | "saved" = "todos") {
  const url = new URL(window.location.href);
  // Batch 6: Add to-do lands in To-dos (?view=todos), Add to saved in Saved (?view=saved).
  url.searchParams.set("view", view);
  url.searchParams.delete("message");
  url.searchParams.delete("thread");
  url.searchParams.delete("tab");
  window.history.pushState(null, "", url);
  window.dispatchEvent(new PopStateEvent("popstate"));
}

// Messages only carry is_starred, so to-dos (batch 6: a kind of saved item)
// are looked up once per page (shared by every message) to label the toolbar.
let completedTodos: Promise<Map<string, boolean>> | null = null;
function todoState(channel: string, ts: string) {
  completedTodos ??= loadSaved("all", undefined, "todo").then(
    (result) =>
      new Map(
        result.items.map((item) => [
          `${item.channel}:${item.ts}`,
          Boolean(item.completed),
        ]),
      ),
    () => new Map<string, boolean>(),
  );
  return completedTodos.then((keys) => keys.get(`${channel}:${ts}`));
}

/** Per-message saved / to-do / pin / reminder / copy state and actions. */
export function useMessageActions({
  message,
  channelId,
  currentUserId,
  copyText,
}: {
  message: LiveMessage;
  channelId?: string;
  currentUserId?: string;
  /** Returns the message's rendered text for Copy message; defaults to message.text. */
  copyText?(): string;
}) {
  const [starred, setStarred] = useState(Boolean(message.is_starred));
  const [todoDone, setTodoDone] = useState(false);
  const [isTodo, setIsTodo] = useState(false);
  const [pinnedBy, setPinnedBy] = useState(message.pinned_by);
  const [notice, setNotice] = useState<Notice | null>(null);
  useEffect(
    () => setStarred(Boolean(message.is_starred)),
    [message.is_starred],
  );
  useEffect(() => setPinnedBy(message.pinned_by), [message.pinned_by]);
  useEffect(() => {
    if (!channelId || !message.is_starred) return;
    let live = true;
    void todoState(channelId, message.ts).then((done) => {
      if (!live || done === undefined) return;
      setIsTodo(true);
      setTodoDone(done);
    });
    return () => {
      live = false;
    };
  }, [channelId, message.ts, message.is_starred]);
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(null), 6000);
    return () => clearTimeout(timer);
  }, [notice]);
  async function run(action: () => Promise<void>, done: Notice | string) {
    try {
      await action();
      completedTodos = null;
      setNotice(typeof done === "string" ? { text: done } : done);
    } catch (reason) {
      setNotice({
        text: reason instanceof Error ? `Failed: ${reason.message}` : "Failed.",
      });
    }
  }
  const viewTodos = { label: "View to-dos", run: () => openSavedView("todos") };
  return {
    available: Boolean(channelId),
    starred,
    todoDone,
    isTodo,
    pinnedBy,
    notice,
    dismissNotice: () => setNotice(null),
    notify: (text: string) => setNotice({ text }),
    toggleSaved() {
      if (!channelId) return;
      const next = !starred;
      void run(
        async () => {
          await setSaved(channelId, message.ts, next);
          window.dispatchEvent(new CustomEvent("chatter:saved"));
          setStarred(next);
          setTodoDone(false);
          if (!next) setIsTodo(false);
        },
        next
          ? {
              text: "Added to Saved",
              action: {
                label: "View saved",
                run: () => openSavedView("saved"),
              },
            }
          : "Removed from Saved.",
      );
    },
    /** To-do menu: Move to Saved (stays saved, no longer a to-do). */
    moveToSaved() {
      if (!channelId) return;
      void run(
        async () => {
          await setTodoKind(channelId, message.ts, false);
          window.dispatchEvent(new CustomEvent("chatter:saved"));
          setIsTodo(false);
          setTodoDone(false);
        },
        {
          text: "Moved to Saved",
          action: { label: "View saved", run: () => openSavedView("saved") },
        },
      );
    },
    /** To-do menu: Clear to-do (the toolbar returns to Add to-do). */
    clearTodo() {
      if (!channelId) return;
      void run(async () => {
        await setSaved(channelId, message.ts, false);
        window.dispatchEvent(new CustomEvent("chatter:saved"));
        setStarred(false);
        setIsTodo(false);
        setTodoDone(false);
      }, "To-do cleared.");
    },
    /** Hover toolbar: Add to-do (save, in progress) / Complete to-do. */
    toggleTodo() {
      if (!channelId) return;
      if (starred && isTodo && !todoDone) {
        void run(
          async () => {
            await setSavedCompleted(channelId, message.ts, true);
            window.dispatchEvent(new CustomEvent("chatter:saved"));
            setTodoDone(true);
          },
          { text: "To-do completed.", action: viewTodos },
        );
        return;
      }
      void run(
        async () => {
          await setSaved(channelId, message.ts, true);
          // Re-adding a completed to-do moves it back to In progress.
          await setSavedCompleted(channelId, message.ts, false, true);
          window.dispatchEvent(new CustomEvent("chatter:saved"));
          setStarred(true);
          setIsTodo(true);
          setTodoDone(false);
        },
        { text: "To-do added.", action: viewTodos },
      );
    },
    togglePinned() {
      if (!channelId) return;
      const next = !pinnedBy;
      void run(
        async () => {
          await setPinned(channelId, message.ts, next);
          setPinnedBy(next ? currentUserId : undefined);
          window.dispatchEvent(
            new CustomEvent("chatter:pins", { detail: channelId }),
          );
        },
        next ? "Pinned." : "Un-pinned.",
      );
    },
    remind(time: string, label: string) {
      if (!channelId || !time.trim()) return;
      void run(async () => {
        await addReminder("this message", time.trim(), {
          channel: channelId,
          ts: message.ts,
        });
        window.dispatchEvent(new CustomEvent("chatter:reminders"));
      }, `Got it! I'll remind you about this message ${label}.`);
    },
    copyLink() {
      if (!channelId) return;
      void run(async () => {
        await writeClipboard(await getPermalink(channelId, message.ts));
      }, "Link copied to clipboard.");
    },
    copyMessage() {
      void run(async () => {
        await writeClipboard(copyText?.() ?? message.text);
      }, "Message copied to clipboard.");
    },
  };
}
export type MessageActions = ReturnType<typeof useMessageActions>;

export function MessageNotice({ actions }: { actions: MessageActions }) {
  if (!actions.notice) return null;
  const { text, action } = actions.notice;
  return (
    <p className="message-notice" role="status">
      {text}
      {action ? (
        <>
          {" · "}
          <button
            type="button"
            className="message-notice-action"
            onClick={() => {
              actions.dismissNotice();
              action.run();
            }}
          >
            {action.label}
          </button>
        </>
      ) : null}
    </p>
  );
}

/** Hover-toolbar buttons that sit between "Reply in thread" and More actions. */
export function ToolbarActions({
  actions,
  onForward,
  disabled,
}: {
  actions: MessageActions;
  onForward?(opener: HTMLButtonElement | null): void;
  disabled?: boolean;
}) {
  const todo =
    actions.starred && actions.isTodo && !actions.todoDone
      ? "Complete to-do"
      : "Add to-do";
  return (
    <>
      {onForward ? (
        <button
          type="button"
          className="thread-action"
          aria-label="Forward message…"
          title="Forward message…"
          disabled={disabled}
          onClick={(event) => onForward(event.currentTarget)}
        >
          <Icon name="forward" />
        </button>
      ) : null}
      {actions.available ? (
        <button
          type="button"
          className={`thread-action${todo === "Complete to-do" ? " is-todo" : ""}`}
          aria-label={todo}
          title={todo}
          disabled={disabled}
          onClick={actions.toggleTodo}
        >
          <Icon name="todo" />
        </button>
      ) : null}
    </>
  );
}

type Item = {
  key: string;
  label: string;
  hint?: string;
  run?(): void;
  submenu?: boolean;
  disabled?: boolean;
  title?: string;
  danger?: boolean;
};

// Focusable (unlike visibility: hidden) while the first layout pass measures it.
const HIDDEN: CSSProperties = {
  top: 0,
  right: 0,
  opacity: 0,
  pointerEvents: "none",
};

function keyshortcut(hint: string) {
  return hint === "delete"
    ? "Delete"
    : hint === "⇧⌘S"
      ? "Shift+Meta+S"
      : hint === "⌘C"
        ? "Meta+C"
        : hint;
}

function isEditable(element: Element | null) {
  return Boolean(
    element &&
    element.closest(
      "input, textarea, select, [contenteditable='true'], [contenteditable='']",
    ),
  );
}

function clockLabel(minutes: number) {
  const hour = Math.floor(minutes / 60);
  return `${hour % 12 || 12}:${String(minutes % 60).padStart(2, "0")} ${hour < 12 ? "AM" : "PM"}`;
}

/** MS1: Slack's `Custom…` reminder dialog — When (date) + Time (quarter hours), in the user's zone. */
export function ReminderDialog({
  onSave,
  onClose,
}: {
  onSave(epoch: number, label: string): void;
  onClose(): void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const dateInput = useRef<HTMLInputElement>(null);
  const [clock, setClock] = useState<{ today: string; offset: number } | null>(
    null,
  );
  const [date, setDate] = useState("");
  const [time, setTime] = useState(0);
  const [error, setError] = useState("");
  useEffect(() => {
    dialog.current?.showModal();
    let live = true;
    void loadScheduled().then(
      (body) => {
        if (!live) return;
        const local = new Date((body.world_time + body.timezone.offset) * 1000);
        const today = local.toISOString().slice(0, 10);
        const now = local.getUTCHours() * 60 + local.getUTCMinutes();
        const next = Math.floor(now / 15) * 15 + 15;
        setClock({ today, offset: body.timezone.offset });
        setDate(
          next >= 1440
            ? new Date(Date.parse(`${today}T00:00:00Z`) + 86_400_000)
                .toISOString()
                .slice(0, 10)
            : today,
        );
        setTime(next % 1440);
      },
      () => live && setError("Couldn’t load the workspace time."),
    );
    return () => {
      live = false;
    };
  }, []);
  const tomorrow = clock
    ? new Date(Date.parse(`${clock.today}T00:00:00Z`) + 86_400_000)
        .toISOString()
        .slice(0, 10)
    : "";
  const dayLabel = !clock
    ? ""
    : date === clock.today
      ? "Today"
      : date === tomorrow
        ? "Tomorrow"
        : new Intl.DateTimeFormat("en-US", {
            timeZone: "UTC",
            weekday: "long",
            month: "long",
            day: "numeric",
          }).format(new Date(`${date}T00:00:00Z`));
  function save() {
    if (!clock || !date) return;
    const epoch =
      Date.parse(`${date}T00:00:00Z`) / 1000 + time * 60 - clock.offset;
    const day =
      dayLabel === "Today" || dayLabel === "Tomorrow"
        ? dayLabel.toLowerCase()
        : `on ${dayLabel}`;
    onSave(epoch, `${day} at ${clockLabel(time)}`);
  }
  return (
    <dialog
      ref={dialog}
      className="forward-dialog reminder-dialog"
      aria-label="Reminder"
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onKeyDown={(event) => event.stopPropagation()}
    >
      <header>
        <h2>Reminder</h2>
        <button type="button" aria-label="Close" onClick={onClose}>
          ×
        </button>
      </header>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          save();
        }}
      >
        <label className="reminder-field">
          <span>When</span>
          <span className="reminder-date">
            <span aria-hidden="true">{dayLabel}</span>
            <input
              ref={dateInput}
              type="date"
              aria-label="When"
              value={date}
              min={clock?.today}
              onChange={(event) => setDate(event.target.value)}
            />
            <button
              type="button"
              aria-label="Open calendar"
              onClick={() => {
                try {
                  dateInput.current?.showPicker();
                } catch {
                  dateInput.current?.focus();
                }
              }}
            >
              📅
            </button>
          </span>
        </label>
        <label className="reminder-field">
          <span>Time</span>
          <select
            aria-label="Reminder Time"
            value={time}
            onChange={(event) => setTime(Number(event.target.value))}
          >
            {Array.from({ length: 96 }, (_, index) => index * 15).map(
              (minutes) => (
                <option key={minutes} value={minutes}>
                  {clockLabel(minutes)}
                </option>
              ),
            )}
          </select>
        </label>
        {error ? <p role="alert">{error}</p> : null}
        <div className="reminder-actions">
          <button type="button" onClick={onClose}>
            Cancel
          </button>
          <button
            type="submit"
            className="is-primary"
            disabled={!clock || !date}
          >
            Save
          </button>
        </div>
      </form>
    </dialog>
  );
}

/** "More actions" trigger plus Slack's menu, reminder submenu and per-message shortcuts. */
export function MessageMenu({
  actions,
  message,
  own,
  canPin,
  inConversation,
  disabled,
  openerRef,
  onEdit,
  onDelete,
  onForward,
  onMarkUnread,
  replyNotifications,
  extraItems,
}: {
  actions: MessageActions;
  message: LiveMessage;
  /** Own message the user may edit and delete. */
  own: boolean;
  canPin?: boolean;
  /** DM / group DM: "Pin to this conversation" instead of "Pin to channel". */
  inConversation?: boolean;
  disabled?: boolean;
  openerRef?: RefObject<HTMLButtonElement | null>;
  onEdit?(): void;
  onDelete?(): void;
  /** Toolbar Forward; the menu has no Forward item but the `f` shortcut uses it. */
  onForward?(opener: HTMLButtonElement | null): void;
  onMarkUnread?(): void;
  /** Thread follow state; until a backend exists the item renders disabled. */
  replyNotifications?: { following: boolean; toggle(): void } | null;
  /** Extra caller-provided items (e.g. thread broadcast), shown as their own group before Pin / Delete. */
  extraItems?: { key: string; label: string; run(): void; danger?: boolean }[];
}) {
  const [open, setOpen] = useState<"" | "menu" | "remind">("");
  const [customOpen, setCustomOpen] = useState(false);
  const wrapper = useRef<HTMLSpanElement>(null);
  const ownTrigger = useRef<HTMLButtonElement>(null);
  const trigger = openerRef ?? ownTrigger;
  const menu = useRef<HTMLDivElement>(null);
  const submenu = useRef<HTMLDivElement>(null);
  const pinned = Boolean(actions.pinnedBy);
  const [position, setPosition] = useState<CSSProperties>(HIDDEN);
  // The message list clips overflow, so the menu is portalled and placed with
  // fixed coordinates: below the trigger, or above it when there is no room.
  useLayoutEffect(() => {
    if (!open || !trigger.current || !menu.current) return;
    const anchor = trigger.current.getBoundingClientRect();
    const height = menu.current.offsetHeight;
    const right = Math.max(8, window.innerWidth - anchor.right);
    const below = anchor.bottom + 4;
    setPosition(
      below + height <= window.innerHeight - 8 || anchor.top < height + 12
        ? {
            right,
            top: Math.max(8, Math.min(below, window.innerHeight - height - 8)),
          }
        : { right, top: anchor.top - height - 4 },
    );
  }, [open === "" ? "" : "open"]);
  useEffect(() => {
    if (!open) setPosition(HIDDEN);
  }, [open]);
  const where = inConversation ? "this conversation" : "channel";

  function close(focus = true) {
    setOpen("");
    if (focus) trigger.current?.focus();
  }
  function act(run: () => void) {
    close(false);
    run();
  }
  function rowButton(label: string) {
    const row = wrapper.current?.closest<HTMLElement>(
      "[data-message-ts], .thread-message",
    );
    return (
      row?.querySelector<HTMLButtonElement>(
        `button[aria-label^="${label}"]:not(:disabled)`,
      ) ?? null
    );
  }
  const inThreadPane = () =>
    Boolean(wrapper.current?.closest(".thread-message"));
  const markUnread = onMarkUnread
    ? () => {
        onMarkUnread();
        // The thread pane shows its own notice for thread mark-unread.
        if (!inThreadPane())
          actions.notify("Conversation marked as unread from this message");
      }
    : undefined;

  const todo = actions.starred && actions.isTodo;
  const hasThread =
    Boolean(message.reply_count) ||
    Boolean(message.thread_ts && message.thread_ts !== message.ts);
  const groups: Item[][] = [
    own && onEdit
      ? [
          {
            key: "edit",
            label: "Edit message",
            hint: "E",
            run: () => act(onEdit),
          },
        ]
      : [],
    [
      ...(markUnread
        ? [
            {
              key: "unread",
              label: "Mark unread",
              hint: "U",
              run: () => act(markUnread),
            },
          ]
        : []),
      ...(actions.available
        ? [
            todo
              ? {
                  key: "saved",
                  label: "Move to Saved",
                  hint: "⇧⌘S",
                  run: () => act(actions.moveToSaved),
                }
              : {
                  key: "saved",
                  label: actions.starred ? "Remove from Saved" : "Add to saved",
                  hint: "⇧⌘S",
                  run: () => act(actions.toggleSaved),
                },
            {
              key: "remind",
              label: todo ? "Edit reminder" : "Add a reminder",
              submenu: true,
              run: () => setOpen("remind"),
            },
            ...(todo
              ? [
                  {
                    key: "clear-todo",
                    label: "Clear to-do",
                    run: () => act(actions.clearTodo),
                  },
                ]
              : []),
          ]
        : []),
      ...(own || hasThread || replyNotifications
        ? [
            {
              key: "replies",
              label:
                replyNotifications && !replyNotifications.following
                  ? "Get notified about new replies"
                  : "Turn off notifications for replies",
              run: replyNotifications
                ? () => act(replyNotifications.toggle)
                : undefined,
              disabled: !replyNotifications,
              title: replyNotifications
                ? undefined
                : "Thread notification settings are not available yet",
            },
          ]
        : []),
    ],
    [
      ...(actions.available
        ? [
            {
              key: "link",
              label: "Copy link",
              hint: "L",
              run: () => act(actions.copyLink),
            },
          ]
        : []),
      {
        key: "copy",
        label: "Copy message",
        hint: "⌘C",
        run: () => act(actions.copyMessage),
      },
    ],
    (extraItems ?? []).map((item) => ({ ...item, run: () => act(item.run) })),
    actions.available && canPin
      ? [
          {
            key: "pin",
            label: pinned ? `Un-pin from ${where}` : `Pin to ${where}`,
            hint: "P",
            run: () => act(actions.togglePinned),
          },
        ]
      : [],
    [
      {
        key: "apps",
        label: "Connect to apps",
        submenu: true,
        disabled: true,
        title: "No apps are installed in this workspace",
      },
    ],
    own && onDelete
      ? [
          {
            key: "delete",
            label: "Delete message…",
            hint: "delete",
            danger: true,
            run: () => act(onDelete),
          },
        ]
      : [],
  ].filter((group) => group.length);

  // Focus the first item when a (sub)menu opens.
  const previous = useRef(open);
  useEffect(() => {
    const from = previous.current;
    previous.current = open;
    const target =
      open === "menu" && !from
        ? menu.current
        : open === "remind"
          ? submenu.current
          : null;
    target
      ?.querySelector<HTMLElement>("[role=menuitem]:not([disabled])")
      ?.focus();
  }, [open]);
  // Click outside closes.
  useEffect(() => {
    if (!open) return;
    const onDown = (event: MouseEvent) => {
      const target = event.target as Node;
      if (!wrapper.current?.contains(target) && !menu.current?.contains(target))
        close(false);
    };
    const onEscape = (event: KeyboardEvent) => {
      if (
        event.key === "Escape" &&
        !menu.current?.contains(event.target as Node)
      ) {
        event.preventDefault();
        close();
      }
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onEscape);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onEscape);
    };
  }, [open]);

  // D13 / MS2: single-key shortcuts on the focused or hovered message.
  const shortcut = useRef<(event: KeyboardEvent) => boolean>(() => false);
  shortcut.current = (event) => {
    if (
      disabled ||
      event.altKey ||
      event.ctrlKey ||
      (event.metaKey && !(event.shiftKey && event.key.toLowerCase() === "s"))
    )
      return false;
    const key = event.key.toLowerCase();
    if (event.metaKey && event.shiftKey && key === "s") {
      if (!actions.available) return false;
      (todo ? actions.moveToSaved : actions.toggleSaved)();
      return true;
    }
    if (event.shiftKey) return false;
    if (key === "e" && own && onEdit) onEdit();
    else if (key === "u" && markUnread) markUnread();
    else if (key === "l" && actions.available) actions.copyLink();
    else if (key === "p" && actions.available && canPin) actions.togglePinned();
    else if (key === "m" && actions.available) setCustomOpen(true);
    else if (key === "a" && actions.available) actions.toggleTodo();
    else if (key === "f" && onForward) onForward(rowButton("Forward message"));
    else if (key === "r" && rowButton("Add reaction"))
      rowButton("Add reaction")!.click();
    else if (
      (key === "t" || key === "arrowright") &&
      rowButton("Reply in thread")
    )
      rowButton("Reply in thread")!.click();
    else if ((key === "delete" || key === "backspace") && own && onDelete)
      onDelete();
    else return false;
    return true;
  };
  useEffect(() => {
    const row = wrapper.current?.closest<HTMLElement>(
      "[data-message-ts], .thread-message",
    );
    if (!row) return;
    const onRowKey = (event: KeyboardEvent) => {
      if (event.target === row && shortcut.current(event))
        event.preventDefault();
    };
    const onDocKey = (event: KeyboardEvent) => {
      const active = document.activeElement;
      if (
        active &&
        active !== document.body &&
        (isEditable(active) ||
          active.closest(
            "[data-message-ts], .thread-message, [role=menu], dialog",
          ))
      )
        return;
      if (document.querySelector("dialog[open]")) return;
      if (shortcut.current(event)) event.preventDefault();
    };
    const enter = () => document.addEventListener("keydown", onDocKey);
    const leave = () => document.removeEventListener("keydown", onDocKey);
    row.addEventListener("keydown", onRowKey);
    row.addEventListener("mouseenter", enter);
    row.addEventListener("mouseleave", leave);
    return () => {
      row.removeEventListener("keydown", onRowKey);
      row.removeEventListener("mouseenter", enter);
      row.removeEventListener("mouseleave", leave);
      leave();
    };
  }, []);

  function menuKeys(event: ReactKeyboardEvent<HTMLDivElement>, sub: boolean) {
    const container = event.currentTarget;
    const items = Array.from(
      container.querySelectorAll<HTMLElement>(
        "[role=menuitem]:not([disabled])",
      ),
    ).filter((item) => item.closest("[role=menu]") === container);
    const index = items.indexOf(document.activeElement as HTMLElement);
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      event.stopPropagation();
      const step = event.key === "ArrowDown" ? 1 : -1;
      items[(index + step + items.length) % items.length]?.focus();
    } else if (event.key === "Escape" || (sub && event.key === "ArrowLeft")) {
      event.preventDefault();
      event.stopPropagation();
      if (sub) {
        setOpen("menu");
        requestAnimationFrame(() =>
          menu.current
            ?.querySelector<HTMLElement>("[data-key=remind]")
            ?.focus(),
        );
      } else close();
    } else if (
      !sub &&
      event.key === "ArrowRight" &&
      (document.activeElement as HTMLElement | null)?.dataset.key === "remind"
    ) {
      event.preventDefault();
      event.stopPropagation();
      setOpen("remind");
    }
  }

  const remind = (time: string, label: string) => {
    act(() => actions.remind(time, label));
  };

  return (
    <span className="message-menu" ref={wrapper}>
      <button
        type="button"
        ref={trigger}
        className="thread-action"
        aria-label="More actions"
        title="More actions"
        aria-haspopup="menu"
        aria-expanded={Boolean(open)}
        disabled={disabled}
        onClick={() => (open ? close(false) : setOpen("menu"))}
      >
        <Icon name="more" />
      </button>
      {open
        ? createPortal(
            <div
              className="message-menu-popup is-floating"
              role="menu"
              aria-label="More actions"
              ref={menu}
              style={position}
              onKeyDown={(event) => menuKeys(event, false)}
            >
              {groups.map((group, groupIndex) => (
                <div
                  key={group[0].key}
                  role="none"
                  className="message-menu-group"
                >
                  {groupIndex ? (
                    <div role="separator" className="message-menu-separator" />
                  ) : null}
                  {group.map((item) => (
                    <button
                      key={item.key}
                      type="button"
                      role="menuitem"
                      data-key={item.key}
                      aria-haspopup={item.submenu ? "menu" : undefined}
                      aria-keyshortcuts={
                        item.hint ? keyshortcut(item.hint) : undefined
                      }
                      aria-expanded={
                        item.submenu && !item.disabled
                          ? open === "remind"
                          : undefined
                      }
                      disabled={item.disabled}
                      title={item.title}
                      className={item.danger ? "is-danger" : undefined}
                      onClick={item.run}
                      onMouseEnter={
                        item.key === "remind"
                          ? () => setOpen("remind")
                          : open !== "menu"
                            ? () => setOpen("menu")
                            : undefined
                      }
                    >
                      <span>{item.label}</span>
                      {item.submenu ? (
                        <span className="message-menu-hint" aria-hidden="true">
                          ▸
                        </span>
                      ) : item.hint ? (
                        <kbd className="message-menu-hint" aria-hidden="true">
                          {item.hint}
                        </kbd>
                      ) : null}
                    </button>
                  ))}
                </div>
              ))}
              {open === "remind" ? (
                <div
                  className="message-menu-popup message-menu-submenu"
                  role="menu"
                  aria-label={todo ? "Edit reminder" : "Add a reminder"}
                  ref={submenu}
                  onKeyDown={(event) => menuKeys(event, true)}
                >
                  {reminderPresets.map(([label, time]) => (
                    <button
                      key={time}
                      type="button"
                      role="menuitem"
                      onClick={() =>
                        remind(
                          time,
                          label
                            .replace(/^In /, "in ")
                            .replace(/^(Tomorrow|Monday)/, (day) =>
                              day === "Tomorrow" ? "tomorrow" : "on Monday",
                            ),
                        )
                      }
                    >
                      {label}
                    </button>
                  ))}
                  <div role="separator" className="message-menu-separator" />
                  <button
                    type="button"
                    role="menuitem"
                    aria-keyshortcuts="M"
                    onClick={() => {
                      close(false);
                      setCustomOpen(true);
                    }}
                  >
                    <span>Custom…</span>
                    <kbd className="message-menu-hint" aria-hidden="true">
                      M
                    </kbd>
                  </button>
                </div>
              ) : null}
            </div>,
            document.body,
          )
        : null}
      {customOpen
        ? createPortal(
            <ReminderDialog
              onClose={() => {
                setCustomOpen(false);
                trigger.current?.focus();
              }}
              onSave={(epoch, label) => {
                setCustomOpen(false);
                actions.remind(String(epoch), label);
              }}
            />,
            document.body,
          )
        : null}
    </span>
  );
}

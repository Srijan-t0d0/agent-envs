// Saved items, to-dos, reminders and pins.
import { jsonPost, request, tolerate } from "./client";
import { array, number, object, string } from "./values";
import { type RichBlocks, parseBlocks } from "../rich-text";

export async function setSaved(
  channel: string,
  timestamp: string,
  saved: boolean,
) {
  // Already in the requested state counts as success (idempotent).
  await tolerate(
    jsonPost(`/api/stars.${saved ? "add" : "remove"}`, { channel, timestamp }),
    saved ? "already_starred" : "not_starred",
  );
}

export async function setSavedCompleted(
  channel: string,
  timestamp: string,
  completed: boolean,
  todo?: boolean,
) {
  await jsonPost("/ui/saved-state", {
    channel,
    timestamp,
    completed,
    ...(todo === undefined ? {} : { todo }),
  });
}

/** Move a saved item between the To-dos (todo) and Saved views. */
export async function setTodoKind(
  channel: string,
  timestamp: string,
  todo: boolean,
) {
  await jsonPost("/ui/saved-state", { channel, timestamp, todo });
}

/** "todo" = To-dos view, "saved" = Saved view, "all" = both (legacy Later). */
export type SavedKind = "all" | "todo" | "saved";

export type SavedState = "in_progress" | "completed";

export type SavedEntry = {
  channel: string;
  ts: string;
  unavailable: boolean;
  thread_ts: string | null;
  user: string;
  text: string;
  blocks: RichBlocks | null;
  date_saved: number;
  todo?: boolean;
  completed?: boolean;
};

export async function loadSaved(
  state: SavedState | "all",
  signal?: AbortSignal,
  kind: SavedKind = "all",
): Promise<{ items: SavedEntry[]; counts: Record<SavedState, number> }> {
  const body = await request(`/ui/saved?state=${state}&kind=${kind}`, {
    signal,
  });
  const counts = object(body.counts);
  return {
    counts: {
      in_progress: number(counts.in_progress),
      completed: number(counts.completed),
    },
    items: array(body.items).map((value) => {
      const row = object(value);
      const m = object(row.message);
      return {
        channel: string(row.channel),
        ts: string(m.ts),
        unavailable: m.unavailable === true,
        thread_ts:
          typeof m.thread_ts === "string" && m.thread_ts !== m.ts
            ? m.thread_ts
            : null,
        user: typeof m.user === "string" ? m.user : "",
        text: typeof m.text === "string" ? m.text : "",
        blocks: parseBlocks(m.blocks),
        date_saved: number(row.date_saved),
        todo: row.todo === true,
        completed: row.state === "completed",
      };
    }),
  };
}

export async function setPinned(
  channel: string,
  timestamp: string,
  pinned: boolean,
) {
  await tolerate(
    jsonPost(`/api/pins.${pinned ? "add" : "remove"}`, { channel, timestamp }),
    pinned ? "already_pinned" : "no_pin",
  );
}

export type PinEntry = {
  ts: string;
  thread_ts: string | null;
  user: string;
  text: string;
  created_by: string;
};

export async function loadPins(
  channel: string,
  signal?: AbortSignal,
): Promise<PinEntry[]> {
  const body = await request(
    `/api/pins.list?channel=${encodeURIComponent(channel)}`,
    { signal },
  );
  return array(body.items).map((value) => {
    const row = object(value);
    const m = object(row.message);
    return {
      ts: string(m.ts),
      thread_ts:
        typeof m.thread_ts === "string" && m.thread_ts !== m.ts
          ? m.thread_ts
          : null,
      user: string(m.user),
      text: string(m.text),
      created_by: string(row.created_by),
    };
  });
}

export type ReminderEntry = {
  id: string;
  text: string;
  time: number;
  complete_ts: number;
  channel?: string;
  ts?: string;
};

function reminder(value: unknown): ReminderEntry {
  const row = object(value);
  return {
    id: string(row.id),
    text: string(row.text),
    time: number(row.time),
    complete_ts: number(row.complete_ts),
    ...(typeof row.channel === "string"
      ? { channel: row.channel, ts: string(row.ts) }
      : {}),
  };
}

export async function addReminder(
  text: string,
  time: string,
  target?: { channel: string; ts: string },
) {
  const body = await jsonPost("/api/reminders.add", {
    text,
    time,
    ...(target ?? {}),
  });
  return reminder(body.reminder);
}

export async function loadReminders(
  signal?: AbortSignal,
): Promise<ReminderEntry[]> {
  const body = await request("/api/reminders.list", { signal });
  return array(body.reminders).map(reminder);
}

export async function completeReminder(id: string) {
  await jsonPost("/api/reminders.complete", { reminder: id });
}

export async function deleteReminder(id: string) {
  await jsonPost("/api/reminders.delete", { reminder: id });
}

export async function rescheduleReminder(id: string, time: string) {
  return reminder(
    (await jsonPost("/ui/reminder-reschedule", { reminder: id, time }))
      .reminder,
  );
}

export type TodoEntry = SavedEntry & {
  /** Free-text to-dos only (Add To-do dialog); message to-dos have none. */
  id?: string;
  /** Earliest open reminder (unix seconds), 0 when none. */
  due: number;
  overdue: boolean;
};

export async function loadTodos(signal?: AbortSignal): Promise<TodoEntry[]> {
  const body = await request("/ui/saved?state=all&kind=todo", { signal });
  return array(body.items).map((value) => {
    const row = object(value);
    const base = {
      date_saved: number(row.date_saved),
      todo: true,
      completed: row.state === "completed",
      due: number(row.due ?? 0),
      overdue: row.overdue === true,
    };
    if (row.type === "todo")
      return {
        ...base,
        id: string(row.id),
        channel: "",
        ts: "",
        unavailable: false,
        thread_ts: null,
        user: "",
        text: string(row.text),
        blocks: null,
      };
    const m = object(row.message);
    return {
      ...base,
      channel: string(row.channel),
      ts: string(m.ts),
      unavailable: m.unavailable === true,
      thread_ts:
        typeof m.thread_ts === "string" && m.thread_ts !== m.ts
          ? m.thread_ts
          : null,
      user: typeof m.user === "string" ? m.user : "",
      text: typeof m.text === "string" ? m.text : "",
      blocks: parseBlocks(m.blocks),
    };
  });
}

export async function addTodo(text: string, time?: string) {
  return string(
    (await jsonPost("/ui/todo-add", { text, ...(time ? { time } : {}) })).id,
  );
}

export async function updateTodo(
  id: string,
  change: { completed: boolean } | { clear: true },
) {
  await jsonPost("/ui/todo-update", { id, ...change });
}

export type TodoCleanup =
  | "move_to_saved"
  | "complete"
  | "clear"
  | "remove_deleted";

export async function cleanupTodos(
  action: TodoCleanup,
  scope = "all",
): Promise<number> {
  return number(
    (await jsonPost("/ui/todo-cleanup", { action, scope })).changed,
  );
}

/** Reminders with the reminded message's text and author. */
export type ReminderRow = ReminderEntry & {
  message?: { user: string; text: string; unavailable: boolean };
};

export async function loadReminderRows(
  signal?: AbortSignal,
): Promise<ReminderRow[]> {
  const body = await request("/ui/reminders", { signal });
  return array(body.reminders).map((value) => {
    const row = object(value);
    const m =
      row.message && typeof row.message === "object"
        ? object(row.message)
        : null;
    return {
      id: string(row.id),
      text: string(row.text),
      time: number(row.time),
      complete_ts: number(row.complete_ts),
      ...(typeof row.channel === "string"
        ? { channel: row.channel, ts: string(row.ts) }
        : {}),
      ...(m
        ? {
            message: {
              user: typeof m.user === "string" ? m.user : "",
              text: typeof m.text === "string" ? m.text : "",
              unavailable: m.unavailable === true,
            },
          }
        : {}),
    };
  });
}

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Icon } from "./icons";
import {
  deleteScheduled,
  isInvalidScheduleTime,
  loadScheduled,
  rescheduleScheduled,
  type ScheduleClock,
  type ScheduleDate as When,
  type ScheduledItem,
  type Workspace,
} from "./api";
import "./scheduling.css";
import { formatClock } from "./identity-display";

function localParts(epoch: number, zone: string) {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: zone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date(epoch * 1000));
  const get = (type: string) =>
    parts.find((part) => part.type === type)?.value ?? "00";
  return {
    date: `${get("year")}-${get("month")}-${get("day")}`,
    time: `${get("hour")}:${get("minute")}`,
  };
}
function addDays(date: string, days: number) {
  const value = new Date(`${date}T00:00:00Z`);
  value.setUTCDate(value.getUTCDate() + days);
  return value.toISOString().slice(0, 10);
}
function displayDate(date: string, today: string) {
  if (date === today) return "Today";
  if (today && date === addDays(today, 1)) return "Tomorrow";
  return new Intl.DateTimeFormat("en-US", {
    timeZone: "UTC",
    month: "long",
    day: "numeric",
    year: "numeric",
  }).format(new Date(`${date}T00:00:00Z`));
}
function displayTime(time: string) {
  const [hour, minute] = time.split(":").map(Number);
  return `${hour % 12 || 12}:${String(minute).padStart(2, "0")} ${hour < 12 ? "AM" : "PM"}`;
}
export function scheduledTime(postAt: number, clock: ScheduleClock) {
  const today = localParts(clock.world_time, clock.timezone.name).date;
  const target = localParts(postAt, clock.timezone.name);
  const day =
    target.date === today
      ? "today"
      : target.date === addDays(today, 1)
        ? "tomorrow"
        : new Intl.DateTimeFormat("en-US", {
            timeZone: clock.timezone.name,
            month: "short",
            day: "numeric",
            ...(target.date.slice(0, 4) === today.slice(0, 4)
              ? {}
              : { year: "numeric" }),
          }).format(new Date(postAt * 1000));
  return `${day} at ${formatClock(new Date(postAt * 1000), clock.timezone.name)}`;
}
function timeValue(minutes: number) {
  return `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
}

function parseTime(value: string) {
  const match = /^(\d{1,2}):([0-5]\d)\s*(am|pm)$/i.exec(value.trim());
  if (!match || Number(match[1]) < 1 || Number(match[1]) > 12) return;
  return timeValue(
    ((Number(match[1]) % 12) + (match[3].toLowerCase() === "pm" ? 12 : 0)) *
      60 +
      Number(match[2]),
  );
}
function parseDate(value: string) {
  const iso = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value.trim());
  const numeric = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(value.trim());
  const english = /^([a-z]+)\s+(\d{1,2}),?\s+(\d{4})$/i.exec(value.trim());
  if (!iso && !numeric && !english) return;
  const year = Number(iso?.[1] ?? numeric?.[3] ?? english?.[3]);
  const day = Number(iso?.[3] ?? numeric?.[2] ?? english?.[2]);
  const name = english?.[1].toLowerCase();
  const month = iso
    ? Number(iso[2])
    : numeric
      ? Number(numeric[1])
      : "january february march april may june july august september october november december"
          .split(" ")
          .findIndex((value) => value === name || value.slice(0, 3) === name) +
        1;
  const date = new Date(
    `${String(year).padStart(4, "0")}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}T00:00:00Z`,
  );
  if (
    !Number.isFinite(date.getTime()) ||
    date.getUTCFullYear() !== year ||
    date.getUTCMonth() + 1 !== month ||
    date.getUTCDate() !== day
  )
    return;
  return date.toISOString().slice(0, 10);
}

export function useScheduled() {
  const [data, setData] = useState<Awaited<ReturnType<typeof loadScheduled>>>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const version = useRef(0);
  async function refresh() {
    const current = ++version.current;
    setLoading(true);
    try {
      const next = await loadScheduled();
      if (current === version.current) {
        setData(next);
        setError("");
      }
      return next;
    } catch (reason) {
      if (current === version.current)
        setError("Could not load Scheduled. Refresh before making changes.");
      throw reason;
    } finally {
      if (current === version.current) setLoading(false);
    }
  }
  useEffect(() => {
    void refresh().catch(() => {});
    return () => {
      version.current++;
    };
  }, []);
  return { data, error, loading, refresh };
}

export function ScheduleButton({
  clock,
  disabled,
  onSchedule,
  withinDialog = false,
  label = "Schedule for later",
}: {
  clock?: ScheduleClock;
  disabled: boolean;
  onSchedule(when: When): Promise<void>;
  withinDialog?: boolean;
  label?: string;
}) {
  const [open, setOpen] = useState(false);
  const [modal, setModal] = useState(false);
  const [position, setPosition] = useState({ top: 0, left: 0 });
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    menu.current?.querySelector<HTMLButtonElement>("button")?.focus();
    const close = (event: MouseEvent) => {
      if (
        !menu.current?.contains(event.target as Node) &&
        !button.current?.contains(event.target as Node)
      )
        setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  if (!clock)
    return (
      <button type="button" disabled aria-label={label}>
        <Icon name="chevron" />
      </button>
    );
  const now = localParts(clock.world_time, clock.timezone.name);
  const today = now.date;
  const weekday = new Date(`${today}T00:00:00Z`).getUTCDay();
  const monday = addDays(today, (8 - weekday) % 7 || 7);
  const choices = [
    { label: "Monday at 9:00 AM", when: { date: monday, time: "09:00" } },
  ];
  // Slack offers "Later today at 9:00 AM" before 9 AM local time and, later
  // in the day, the round hour at least two hours ahead (10:40 AM → 1:00 PM).
  const laterHour = Math.ceil(
    (Number(now.time.slice(0, 2)) * 60 + Number(now.time.slice(3, 5)) + 120) /
      60,
  );
  const laterToday =
    now.time < "09:00"
      ? "09:00"
      : laterHour <= 23
        ? `${String(laterHour).padStart(2, "0")}:00`
        : null;
  if (laterToday)
    choices.push({
      label: `Later today at ${displayTime(laterToday)}`,
      when: { date: today, time: laterToday },
    });
  const tomorrow = addDays(today, 1);
  if (tomorrow !== monday)
    choices.push({
      label: "Tomorrow at 9:00 AM",
      when: { date: tomorrow, time: "09:00" },
    });
  const recent = clock.recent_custom_time;
  if (recent != null && recent > clock.world_time) {
    const when = localParts(recent, clock.timezone.name);
    choices.push({
      label: `${when.date === today ? "Later today" : displayDate(when.date, today)} at ${displayTime(when.time)}`,
      when,
    });
  }
  const quickChoices = choices
    .sort(
      (a, b) =>
        a.when.date.localeCompare(b.when.date) ||
        a.when.time.localeCompare(b.when.time),
    )
    .filter(
      (item, index, all) =>
        all.findIndex(
          (other) =>
            other.when.date === item.when.date &&
            other.when.time === item.when.time,
        ) === index,
    );
  const choose = (when: When) => {
    setOpen(false);
    void onSchedule(when).catch(() => {});
  };
  return (
    <>
      <button
        ref={button}
        type="button"
        className="schedule-chevron"
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={open}
        disabled={disabled}
        onClick={() => {
          const rect = button.current!.getBoundingClientRect();
          const width = Math.min(262, window.innerWidth - 16);
          const height = Math.min(
            91 + quickChoices.length * 30,
            window.innerHeight - 16,
          );
          setPosition({
            left: Math.max(
              8,
              Math.min(window.innerWidth - width - 8, rect.right - width),
            ),
            top: Math.max(
              8,
              Math.min(window.innerHeight - height - 8, rect.top - height),
            ),
          });
          setOpen(!open);
        }}
      >
        <Icon name="chevron" />
      </button>
      {open
        ? createPortal(
            <div
              ref={menu}
              className="schedule-menu"
              role="menu"
              style={position}
              onKeyDown={(event) => {
                if (event.key === "Escape") {
                  event.stopPropagation();
                  setOpen(false);
                  button.current?.focus();
                } else if (
                  ["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)
                ) {
                  event.preventDefault();
                  const items = Array.from(
                    event.currentTarget.querySelectorAll<HTMLButtonElement>(
                      '[role="menuitem"]',
                    ),
                  );
                  const index = items.indexOf(
                    document.activeElement as HTMLButtonElement,
                  );
                  const next =
                    event.key === "Home"
                      ? 0
                      : event.key === "End"
                        ? items.length - 1
                        : (index +
                            (event.key === "ArrowDown" ? 1 : -1) +
                            items.length) %
                          items.length;
                  items[next]?.focus();
                }
              }}
            >
              <div className="schedule-menu-heading">Schedule message</div>
              {quickChoices.map(({ label, when }) => (
                <button
                  key={`${when.date}T${when.time}`}
                  role="menuitem"
                  onClick={() => choose(when)}
                >
                  {label}
                </button>
              ))}
              <div className="schedule-menu-separator" role="separator" />
              <button
                role="menuitem"
                onClick={() => {
                  setOpen(false);
                  setModal(true);
                }}
              >
                Custom time
              </button>
            </div>,
            withinDialog
              ? (button.current?.closest("dialog") ?? document.body)
              : document.body,
          )
        : null}
      {modal ? (
        <ScheduleModal
          clock={clock}
          onClose={() => {
            setModal(false);
            button.current?.focus();
          }}
          onSubmit={onSchedule}
        />
      ) : null}
    </>
  );
}

export function ScheduleModal({
  clock,
  initial,
  onClose,
  onSubmit,
}: {
  clock: ScheduleClock;
  initial?: number;
  onClose(): void;
  onSubmit(when: When): Promise<void>;
}) {
  const now = localParts(clock.world_time, clock.timezone.name);
  const currentMinutes =
    Number(now.time.slice(0, 2)) * 60 + Number(now.time.slice(3));
  const firstHour = (Math.floor(currentMinutes / 60) + 1) * 60;
  const initialValue =
    initial === undefined
      ? {
          date: firstHour < 1440 ? now.date : addDays(now.date, 1),
          time: timeValue(firstHour < 1440 ? firstHour : 0),
        }
      : localParts(initial, clock.timezone.name);
  const minimum = localParts(clock.world_time + 300, clock.timezone.name);
  const maximum = localParts(
    clock.world_time + 120 * 86400,
    clock.timezone.name,
  );
  function bounded(value: string) {
    return value < `${minimum.date}T${minimum.time}`
      ? `${minimum.date}T${minimum.time}`
      : value > `${maximum.date}T${maximum.time}`
        ? `${maximum.date}T${maximum.time}`
        : value;
  }
  const initialDateTime = bounded(`${initialValue.date}T${initialValue.time}`);
  const [date, setDate] = useState(initialDateTime.slice(0, 10));
  const [dateQuery, setDateQuery] = useState<string>();
  const [time, setTime] = useState(initialDateTime.slice(11));
  const [month, setMonth] = useState(initialDateTime.slice(0, 7));
  const [calendar, setCalendar] = useState(false);
  const [query, setQuery] = useState<string>();
  const [timeOpen, setTimeOpen] = useState(false);
  const [pending, setPending] = useState(false);
  const submitLock = useRef(false);
  const [error, setError] = useState<
    { date: string; time: string } | "unknown"
  >();
  const blockedByError =
    error === "unknown" ||
    (typeof error === "object" && error.date === date && error.time === time);
  const dialog = useRef<HTMLDialogElement>(null);
  const dateButton = useRef<HTMLButtonElement>(null);
  const [calendarPosition, setCalendarPosition] = useState({ left: 8, top: 8 });
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  function available(value: string) {
    return bounded(`${date}T${value}`) === `${date}T${value}`;
  }
  const times = Array.from({ length: 96 }, (_, i) => timeValue(i * 15)).filter(
    available,
  );
  const filtered = times.filter((value) =>
    displayTime(value)
      .toLowerCase()
      .includes(query?.toLowerCase() ?? ""),
  );
  const [year, mon] = month.split("-").map(Number);
  const firstDay = new Date(Date.UTC(year, mon - 1, 1)).getUTCDay();
  const days = new Date(Date.UTC(year, mon, 0)).getUTCDate();
  function monthAt(delta: number) {
    return new Date(Date.UTC(year, mon - 1 + delta, 1))
      .toISOString()
      .slice(0, 7);
  }
  function moveMonth(delta: number) {
    setMonth(monthAt(delta));
  }
  function selectDate(value: string, focus = true) {
    const next = bounded(`${value}T${time}`);
    setDate(next.slice(0, 10));
    setTime(next.slice(11));
    setMonth(next.slice(0, 7));
    setDateQuery(undefined);
    setCalendar(false);
    if (focus) dateButton.current?.focus();
  }
  function commitDate() {
    const value = dateQuery === undefined ? undefined : parseDate(dateQuery);
    if (value) selectDate(value, false);
    else setDateQuery(undefined);
  }
  function commitTime() {
    const value = parseTime(query ?? "");
    if (!value || !available(value)) return false;
    setTime(value);
    return true;
  }
  function openCalendar() {
    const rect = dateButton.current!.parentElement!.getBoundingClientRect();
    const width = Math.min(349, window.innerWidth - 16);
    setCalendarPosition({
      left: Math.max(
        8,
        Math.min(window.innerWidth - width - 8, rect.right - 4 - width),
      ),
      top: Math.max(
        8,
        Math.min(
          window.innerHeight - Math.min(372, window.innerHeight - 16) - 8,
          rect.bottom - 4,
        ),
      ),
    });
    setCalendar(true);
    setTimeOpen(false);
  }
  return (
    <dialog
      ref={dialog}
      className="schedule-dialog"
      aria-label="Schedule message"
      onKeyDown={(event) => {
        if (event.key === "Escape") event.stopPropagation();
      }}
      onCancel={(event) => {
        event.preventDefault();
        event.stopPropagation();
        if (calendar) {
          setCalendar(false);
          dateButton.current?.focus();
        } else if (timeOpen) {
          setTimeOpen(false);
          setQuery(undefined);
        } else if (!pending) onClose();
      }}
    >
      <header>
        <div>
          <h2>Schedule message</h2>
          <p>Time zone: {clock.timezone.label}</p>
        </div>
        <button
          type="button"
          aria-label="Close"
          onClick={onClose}
          disabled={pending}
        >
          ×
        </button>
      </header>
      <fieldset
        className="schedule-fields"
        disabled={pending}
        aria-label="Schedule date and time"
      >
        <div
          className="schedule-date-wrap"
          onBlur={(event) => {
            if (!event.currentTarget.contains(event.relatedTarget))
              commitDate();
          }}
        >
          <div className="schedule-field">
            <label className="schedule-field-label">
              <svg
                className="schedule-field-icon"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.7"
                aria-hidden="true"
              >
                <rect x="3" y="5" width="18" height="16" rx="2" />
                <path d="M7 3v4M17 3v4M3 9h18M7 13h2m3 0h2m3 0h1M7 17h2m3 0h2" />
              </svg>
              <input
                aria-label="Date"
                aria-haspopup="dialog"
                aria-expanded={calendar}
                value={dateQuery ?? displayDate(date, now.date)}
                onFocus={openCalendar}
                onChange={(event) => setDateQuery(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter") {
                    event.preventDefault();
                    commitDate();
                    setCalendar(false);
                  }
                }}
              />
            </label>
            <button
              ref={dateButton}
              type="button"
              className="schedule-date-trigger"
              aria-label="Open calendar"
              aria-haspopup="dialog"
              aria-expanded={calendar}
              onClick={() => {
                if (calendar) setCalendar(false);
                else openCalendar();
              }}
            >
              <Icon name="chevron" />
            </button>
          </div>
          {calendar ? (
            <div
              className="schedule-calendar"
              style={calendarPosition}
              role="dialog"
              aria-label="Choose date"
            >
              <div className="calendar-header">
                <button
                  type="button"
                  aria-label="Previous year"
                  disabled={monthAt(-12) < minimum.date.slice(0, 7)}
                  onClick={() => moveMonth(-12)}
                >
                  «
                </button>
                <button
                  type="button"
                  aria-label="Previous month"
                  disabled={month <= minimum.date.slice(0, 7)}
                  onClick={() => moveMonth(-1)}
                >
                  ‹
                </button>
                <strong>
                  {new Intl.DateTimeFormat("en-US", {
                    timeZone: "UTC",
                    month: "long",
                    year: "numeric",
                  }).format(new Date(Date.UTC(year, mon - 1, 1)))}
                </strong>
                <button
                  type="button"
                  aria-label="Next month"
                  disabled={month >= maximum.date.slice(0, 7)}
                  onClick={() => moveMonth(1)}
                >
                  ›
                </button>
                <button
                  type="button"
                  aria-label="Next year"
                  disabled={monthAt(12) > maximum.date.slice(0, 7)}
                  onClick={() => moveMonth(12)}
                >
                  »
                </button>
              </div>
              <div className="calendar-week">
                {["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"].map((day) => (
                  <span key={day}>{day}</span>
                ))}
              </div>
              <div className="calendar-grid">
                {Array.from({ length: firstDay }, (_, i) => (
                  <span key={`empty${i}`} />
                ))}
                {Array.from({ length: days }, (_, i) => {
                  const value = `${month}-${String(i + 1).padStart(2, "0")}`;
                  return (
                    <button
                      type="button"
                      key={value}
                      disabled={value < minimum.date || value > maximum.date}
                      className={value === date ? "selected" : ""}
                      aria-label={displayDate(value, "")}
                      aria-pressed={value === date}
                      onClick={() => selectDate(value)}
                    >
                      <span>{i + 1}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          ) : null}
        </div>
        <div className="schedule-time-wrap">
          <span className="schedule-time-icon">
            <Icon name="clock" />
          </span>
          <input
            role="combobox"
            aria-label="Time"
            aria-autocomplete="list"
            aria-expanded={timeOpen}
            aria-controls="schedule-time-options"
            value={timeOpen && query !== undefined ? query : displayTime(time)}
            onFocus={() => {
              setCalendar(false);
              setTimeOpen(true);
            }}
            onChange={(event) => {
              setQuery(event.target.value);
              setTimeOpen(true);
            }}
            onBlur={() => {
              commitTime();
              setTimeOpen(false);
              setQuery(undefined);
            }}
            onKeyDown={(event) => {
              if (event.key === "ArrowDown" || event.key === "ArrowUp") {
                event.preventDefault();
                setTimeOpen(true);
                if (filtered.length) {
                  const index = filtered.indexOf(time);
                  setTime(
                    filtered[
                      Math.max(
                        0,
                        Math.min(
                          filtered.length - 1,
                          index + (event.key === "ArrowDown" ? 1 : -1),
                        ),
                      )
                    ],
                  );
                  setQuery(undefined);
                }
              } else if (event.key === "Enter") {
                event.preventDefault();
                if (commitTime()) {
                  setTimeOpen(false);
                  setQuery(undefined);
                }
              }
            }}
          />
          <span className="schedule-time-chevron">
            <Icon name="chevron" />
          </span>
          {timeOpen ? (
            <div
              className="schedule-time-list"
              id="schedule-time-options"
              role="listbox"
            >
              {filtered.map((value) => (
                <button
                  type="button"
                  role="option"
                  tabIndex={-1}
                  aria-selected={value === time}
                  key={value}
                  onPointerDown={(event) => event.preventDefault()}
                  onPointerUp={(event) => {
                    if (event.pointerType === "touch") {
                      event.preventDefault();
                      setTime(value);
                      setQuery(undefined);
                      setTimeOpen(false);
                    }
                  }}
                  onClick={() => {
                    setTime(value);
                    setQuery(undefined);
                    setTimeOpen(false);
                  }}
                >
                  {displayTime(value)}
                </button>
              ))}
            </div>
          ) : null}
        </div>
      </fieldset>
      {blockedByError ? (
        <p role="alert" className="schedule-error">
          {error === "unknown"
            ? "Schedule not confirmed. Check Scheduled before trying again."
            : "This local time does not exist. Choose another time."}
        </p>
      ) : null}
      <footer>
        <button type="button" onClick={onClose} disabled={pending}>
          Cancel
        </button>
        <button
          type="button"
          className="schedule-primary"
          disabled={pending || blockedByError || !available(time)}
          onClick={async () => {
            if (submitLock.current) return;
            submitLock.current = true;
            setPending(true);
            setError(undefined);
            try {
              await onSubmit({ date, time, remember_time: true });
              onClose();
            } catch (reason) {
              setError(
                isInvalidScheduleTime(reason) ? { date, time } : "unknown",
              );
            } finally {
              submitLock.current = false;
              setPending(false);
            }
          }}
        >
          Schedule Message
        </button>
      </footer>
    </dialog>
  );
}

export function ScheduledList({
  scheduled,
  workspace,
  onEdit,
  onSend,
  onCancelDraft,
  onRefresh,
}: {
  scheduled: ReturnType<typeof useScheduled>;
  workspace: Workspace;
  onEdit(item: ScheduledItem): Promise<void>;
  onSend(item: ScheduledItem): Promise<void>;
  onCancelDraft(item: ScheduledItem): Promise<void>;
  onRefresh(): Promise<void>;
}) {
  const [dialog, setDialog] = useState<{
    kind: "send" | "delete" | "reschedule";
    item: ScheduledItem;
  }>();
  const [menu, setMenu] = useState<string>();
  const [showBanner, setShowBanner] = useState(true);
  const [menuPosition, setMenuPosition] = useState({ left: 0, top: 0 });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [blocked, setBlocked] = useState(false);
  const actionLock = useRef(false);
  const menuOpener = useRef<HTMLButtonElement>(null);
  const confirm = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (dialog && dialog.kind !== "reschedule") {
      confirm.current?.showModal();
      if (dialog.kind === "delete")
        confirm.current
          ?.querySelector<HTMLButtonElement>(".draft-confirm-delete")
          ?.focus();
    }
  }, [dialog]);
  function name(item: ScheduledItem) {
    if (item.destination_available === false) return "No destination";
    const channel = workspace.channels.find((c) => c.id === item.channel_id);
    if (!channel) return item.channel_id;
    if (!channel.is_im && !channel.is_mpim) return `#${channel.name}`;
    return (
      channel.group_display_name ||
      channel.members
        ?.filter((id) => id !== workspace.userId)
        .map(
          (id) =>
            workspace.users.find((user) => user.id === id)?.real_name ?? id,
        )
        .join(", ") ||
      workspace.users.find((user) => user.id === workspace.userId)?.real_name ||
      "You"
    );
  }
  async function act(action: () => Promise<unknown>) {
    if (actionLock.current || blocked) return false;
    actionLock.current = true;
    setBusy(true);
    setError("");
    let completed = false;
    try {
      await action();
      completed = true;
      setDialog(undefined);
      setMenu(undefined);
      await onRefresh();
      return true;
    } catch (reason) {
      if (
        !completed &&
        dialog?.kind === "reschedule" &&
        isInvalidScheduleTime(reason)
      )
        throw reason;
      setDialog(undefined);
      setMenu(undefined);
      setBlocked(true);
      setError(
        completed
          ? "Action completed, but Scheduled could not be refreshed. Refresh Scheduled before making another change."
          : "Action not confirmed. Your message is kept; refresh Scheduled to check the authoritative state before trying again.",
      );
      return false;
    } finally {
      actionLock.current = false;
      setBusy(false);
    }
  }
  return (
    <>
      {scheduled.error || error ? (
        <p role="alert" className="drafts-empty">
          {error || scheduled.error}{" "}
          <button
            onClick={() =>
              void onRefresh()
                .then(() => {
                  setBlocked(false);
                  setError("");
                })
                .catch(() => {
                  setBlocked(true);
                  setError(
                    "Could not refresh Scheduled and drafts. Refresh again before making changes.",
                  );
                })
            }
          >
            Refresh Scheduled
          </button>
        </p>
      ) : null}
      {showBanner && scheduled.data ? (
        <div className="scheduled-banner">
          <div>
            <strong>All your outgoing messages</strong>
            <p>
              Everything you send, draft, and schedule can now be found here.
            </p>
          </div>
          <button
            type="button"
            aria-label="Dismiss outgoing messages notice"
            onClick={() => setShowBanner(false)}
          >
            ×
          </button>
        </div>
      ) : null}
      {scheduled.loading && !scheduled.data ? (
        <p role="status" className="drafts-empty">
          Loading scheduled messages…
        </p>
      ) : !scheduled.data ? null : !scheduled.data.messages.length ? (
        scheduled.error ? null : (
          <p className="drafts-empty">Write now, send later</p>
        )
      ) : (
        <ul aria-label="Scheduled messages">
          {scheduled.data.messages.map((item) => (
            <li key={item.id} className="scheduled-row">
              <div className="draft-icon">{item.thread_ts ? "↳" : "#"}</div>
              <div className="scheduled-content">
                <div className="scheduled-row-header">
                  <strong>
                    {item.thread_ts && item.destination_available !== false
                      ? `Thread in ${name(item).replace(/^#/, "")}`
                      : name(item)}
                  </strong>
                  <span>
                    Send {scheduledTime(item.post_at, scheduled.data!)}
                  </span>
                </div>
                {item.thread_ts ? <small>Just you</small> : null}
                <p>
                  {item.message_link
                    ? (item.author_text || item.text).replaceAll(
                        item.message_link.permalink,
                        item.message_link.label,
                      )
                    : item.author_text || item.text}
                </p>
              </div>
              <div className="scheduled-actions">
                <button
                  disabled={busy || blocked}
                  aria-label="Edit message"
                  title="Edit message"
                  onClick={() => void act(() => onEdit(item))}
                >
                  <Icon name="compose" />
                </button>
                {item.destination_available !== false ? (
                  <>
                    <button
                      disabled={busy || blocked}
                      aria-label="Reschedule message"
                      title="Reschedule message"
                      onClick={() => setDialog({ kind: "reschedule", item })}
                    >
                      <Icon name="clock" />
                    </button>
                    <button
                      disabled={busy || blocked}
                      aria-label="Send message"
                      title="Send message"
                      onClick={() => setDialog({ kind: "send", item })}
                    >
                      <Icon name="send" />
                    </button>
                  </>
                ) : null}
                <button
                  disabled={busy || blocked}
                  aria-label="More actions"
                  title="More actions"
                  aria-expanded={menu === item.id}
                  onClick={(event) => {
                    menuOpener.current = event.currentTarget;
                    const rect = event.currentTarget.getBoundingClientRect();
                    setMenuPosition({
                      left: Math.max(
                        8,
                        Math.min(window.innerWidth - 248, rect.right - 240),
                      ),
                      top: Math.max(
                        8,
                        Math.min(window.innerHeight - 100, rect.bottom),
                      ),
                    });
                    setMenu(menu === item.id ? undefined : item.id);
                  }}
                >
                  <Icon name="more" />
                </button>
                {menu === item.id
                  ? createPortal(
                      <div
                        className="scheduled-more"
                        role="menu"
                        style={menuPosition}
                        onKeyDown={(event) => {
                          if (event.key === "Escape") {
                            setMenu(undefined);
                            menuOpener.current?.focus();
                          }
                        }}
                      >
                        <button
                          role="menuitem"
                          onClick={() => void act(() => onCancelDraft(item))}
                        >
                          Cancel schedule and save to drafts
                        </button>
                        <button
                          role="menuitem"
                          onClick={() => {
                            setMenu(undefined);
                            setDialog({ kind: "delete", item });
                          }}
                        >
                          Delete message
                        </button>
                      </div>,
                      document.body,
                    )
                  : null}
              </div>
            </li>
          ))}
        </ul>
      )}
      {dialog?.kind === "reschedule" && scheduled.data ? (
        <ScheduleModal
          clock={scheduled.data}
          initial={dialog.item.post_at}
          onClose={() => setDialog(undefined)}
          onSubmit={async (when) => {
            if (
              !(await act(() =>
                rescheduleScheduled(dialog.item.id, dialog.item.revision, when),
              ))
            )
              throw new Error("Reschedule not confirmed.");
          }}
        />
      ) : null}
      {dialog && dialog.kind !== "reschedule" ? (
        <dialog
          ref={confirm}
          className={
            dialog.kind === "delete"
              ? "draft-delete scheduled-delete"
              : "draft-delete"
          }
          aria-label={
            dialog.kind === "send" ? "Send now?" : "Delete scheduled message?"
          }
          onCancel={(event) => {
            event.preventDefault();
            if (!busy) setDialog(undefined);
          }}
        >
          <header>
            <h2>
              {dialog.kind === "send"
                ? "Send now?"
                : "Delete scheduled message?"}
            </h2>
            <button
              aria-label="Close"
              disabled={busy}
              onClick={() => setDialog(undefined)}
            >
              ×
            </button>
          </header>
          <p>
            Are you sure you want to{" "}
            {dialog.kind === "send" ? "send" : "delete"} this message to{" "}
            {name(dialog.item)}
            {dialog.kind === "send" ? " now" : ""}?
          </p>
          <div className="draft-delete-actions">
            {dialog.kind === "send" ? (
              <button disabled={busy} onClick={() => setDialog(undefined)}>
                Send Later
              </button>
            ) : (
              <button
                disabled={busy || blocked}
                onClick={() => void act(() => onCancelDraft(dialog.item))}
              >
                Save as Draft
              </button>
            )}
            <button disabled={busy} onClick={() => setDialog(undefined)}>
              Cancel
            </button>
            <button
              disabled={busy || blocked}
              autoFocus={dialog.kind === "delete"}
              className={
                dialog.kind === "delete"
                  ? "draft-confirm-delete"
                  : "schedule-primary"
              }
              onClick={() =>
                void act(() =>
                  dialog.kind === "send"
                    ? onSend(dialog.item)
                    : deleteScheduled(dialog.item.id, dialog.item.revision),
                )
              }
            >
              {dialog.kind === "send" ? "Send Now" : "Delete"}
            </button>
          </div>
        </dialog>
      ) : null}
    </>
  );
}

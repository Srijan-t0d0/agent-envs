import { useEffect, useRef, useState } from "react";
import type { Channel, Workspace } from "./api";
import { DraftStatus, type useDrafts } from "./useDrafts";
import type { useComposeDrafts } from "./useComposeDrafts";
import { ScheduledList, type useScheduled } from "./Scheduling";
import { loadSent, type ScheduledItem } from "./api";
import { Sent } from "./Sent";
import { dayKey, formatClock, formatDateTime } from "./identity-display";

export type OutgoingTab = "drafts" | "scheduled" | "sent";

function ordinal(day: number) {
  const tens = day % 100;
  if (tens >= 11 && tens <= 13) return `${day}th`;
  return `${day}${["th", "st", "nd", "rd"][day % 10] ?? "th"}`;
}
// Source cards: today "12:48 AM", earlier "Nov 6th" (year added when it differs).
// Shown in the user's time-zone preference, like message timestamps (formatClock).
export function draftTime(updatedUs: number, nowSeconds: number) {
  const local = new Date(Math.floor(updatedUs / 1000));
  const today = new Date(nowSeconds * 1000);
  const [y, , d] = dayKey(local).split("-");
  if (dayKey(local) === dayKey(today)) return formatClock(local);
  const month = formatDateTime(local, { month: "short" });
  const year = y === dayKey(today).slice(0, 4) ? "" : `, ${y}`;
  return `${month} ${ordinal(Number(d))}${year}`;
}

export function Drafts({
  drafts,
  composeDrafts,
  workspace,
  onOpen,
  onOpenCompose,
  scheduled,
  onEditScheduled,
  onTabChange,
  onSendScheduled,
  onCancelScheduled,
  tab,
  onOpenSent,
  onMissingChannels,
}: {
  drafts: ReturnType<typeof useDrafts>;
  composeDrafts: ReturnType<typeof useComposeDrafts>;
  workspace: Workspace;
  onOpen(channel: Channel, thread?: string): void;
  onOpenCompose(id: string): void;
  scheduled: ReturnType<typeof useScheduled>;
  onEditScheduled(item: ScheduledItem): Promise<void>;
  onTabChange(tab: OutgoingTab): void;
  onOpenSent(channel: Channel, thread?: string, message?: string): void;
  onMissingChannels(signal: AbortSignal): void;
  onSendScheduled(item: ScheduledItem): Promise<void>;
  onCancelScheduled(item: ScheduledItem): Promise<void>;
  tab: OutgoingTab;
}) {
  const [deleting, setDeleting] = useState<
    | { draft: { channel: string; thread_ts: string }; generation: number }
    | { compose: string; generation: number }
  >();
  const [editing, setEditing] = useState(false);
  const [selected, setSelected] = useState<Record<string, number>>({});
  const [selectionDelete, setSelectionDelete] =
    useState<Record<string, number>>();
  const [selectionError, setSelectionError] = useState("");
  const confirmation = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (tab !== "drafts") {
      setEditing(false);
      setSelected({});
      setSelectionError("");
      return;
    }
    // Opening Drafts adopts out-of-band saves; local edits are never replaced.
    void drafts.refresh().catch(() => {});
    void composeDrafts.refresh().catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab]);
  useEffect(() => {
    if (selectionDelete || deleting) {
      confirmation.current?.showModal();
      confirmation.current
        ?.querySelector<HTMLButtonElement>(".draft-confirm-delete")
        ?.focus();
    }
  }, [selectionDelete, deleting]);
  function closeDelete() {
    confirmation.current?.close();
    setSelectionDelete(undefined);
    setDeleting(undefined);
  }
  const compose = composeDrafts.list();
  const visible = drafts
    .list()
    .filter((value) =>
      workspace.channels.some(
        (channel) =>
          channel.id === value.saved.channel &&
          channel.is_member &&
          !channel.is_archived,
      ),
    );
  const draftCount = visible.length + compose.length;
  const draftLabel = draftCount ? `Drafts ${draftCount}` : "Drafts (0)";
  const ordinaryKey = (channel: string, thread: string) =>
    JSON.stringify(["draft", channel, thread]);
  const composeKey = (id: string) => JSON.stringify(["compose", id]);
  const selectable = [
    ...visible
      .filter((value) => !value.saving && !value.error)
      .map((value) => ({
        key: ordinaryKey(value.saved.channel, value.saved.thread_ts),
        generation: value.generation,
      })),
    ...compose
      .filter((value) => !value.saving && !value.error)
      .map((value) => ({
        key: composeKey(value.current.id),
        generation: value.generation,
      })),
  ];
  // One list, newest content save first (stable for equal or unknown times).
  const rows = [
    ...visible.map((value) => ({
      kind: "draft" as const,
      value,
      updated: value.saved.updated_us ?? 0,
    })),
    ...compose.map((value) => ({
      kind: "compose" as const,
      value,
      updated: value.saved.updated_us ?? 0,
    })),
  ].sort((a, b) => b.updated - a.updated);
  const count = Object.keys(selected).length;
  const deleteCount = Object.keys(selectionDelete ?? {}).length;
  function toggle(key: string, generation: number) {
    setSelected((previous) => {
      const next = { ...previous };
      if (key in next) delete next[key];
      else next[key] = generation;
      return next;
    });
  }
  function label(channel: Channel, named = true) {
    if (!channel.is_im && !channel.is_mpim) return `#${channel.name}`;
    return (
      (named && channel.group_display_name) ||
      channel.members
        ?.filter((id) => id !== workspace.userId)
        .map(
          (id) =>
            workspace.users.find((user) => user.id === id)?.real_name ?? id,
        )
        .join(", ") ||
      "You"
    );
  }
  // Batch 7: Slack's Drafts & sent tabs (role=tab), arrow keys move between them.
  const tabEntries: [OutgoingTab, string][] = [
    ["drafts", draftLabel],
    [
      "scheduled",
      `Scheduled${scheduled.data && !scheduled.error ? ` (${scheduled.data.messages.length})` : ""}`,
    ],
    ["sent", "Sent"],
  ];
  function chooseTab(next: OutgoingTab) {
    if (next === tab) return;
    onTabChange(next);
    if (next === "scheduled") void scheduled.refresh().catch(() => {});
  }
  const tabs = (
    <div
      className="draft-tabs"
      role="tablist"
      aria-label="Outgoing messages"
      onKeyDown={(event) => {
        if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
        event.preventDefault();
        const index = tabEntries.findIndex(([id]) => id === tab);
        const next =
          tabEntries[
            (index + (event.key === "ArrowRight" ? 1 : tabEntries.length - 1)) %
              tabEntries.length
          ][0];
        chooseTab(next);
        requestAnimationFrame(() =>
          document
            .querySelector<HTMLElement>(`.draft-tabs [data-tab="${next}"]`)
            ?.focus(),
        );
      }}
    >
      {tabEntries.map(([id, label]) => (
        <button
          key={id}
          type="button"
          role="tab"
          data-tab={id}
          aria-selected={tab === id}
          tabIndex={tab === id ? 0 : -1}
          onClick={() => chooseTab(id)}
        >
          {label}
        </button>
      ))}
    </div>
  );
  if (tab !== "drafts")
    return (
      <section className="drafts-view" aria-label="Drafts & sent">
        <header>
          <h1>Drafts &amp; sent</h1>
        </header>
        {tabs}
        {tab === "sent" ? (
          <Sent
            load={loadSent}
            workspace={workspace}
            onOpen={onOpenSent}
            onMissingChannels={onMissingChannels}
          />
        ) : (
          <ScheduledList
            scheduled={scheduled}
            workspace={workspace}
            onEdit={onEditScheduled}
            onSend={onSendScheduled}
            onCancelDraft={onCancelScheduled}
            onRefresh={async () => {
              await Promise.all([scheduled.refresh(), composeDrafts.refresh()]);
            }}
          />
        )}
      </section>
    );
  return (
    <section className="drafts-view" aria-label="Drafts & sent">
      <header>
        <h1>Drafts &amp; sent</h1>
        <div className="draft-actions">
          {editing ? (
            <>
              <button
                disabled={!count}
                onClick={() => setSelectionDelete({ ...selected })}
              >
                Delete
              </button>
              <button
                onClick={() => {
                  setEditing(false);
                  setSelected({});
                  setSelectionError("");
                }}
              >
                Done
              </button>
            </>
          ) : (
            <button onClick={() => setEditing(true)}>Edit</button>
          )}
        </div>
      </header>
      {editing ? (
        <div className="draft-select-all">
          <label>
            <input
              type="checkbox"
              checked={
                selectable.length > 0 &&
                selectable.every(({ key }) => key in selected)
              }
              onChange={(event) =>
                setSelected(
                  event.target.checked
                    ? Object.fromEntries(
                        selectable.map(({ key, generation }) => [
                          key,
                          generation,
                        ]),
                      )
                    : {},
                )
              }
            />{" "}
            {count ? `Selected (${count})` : "Select all"}
          </label>
        </div>
      ) : (
        tabs
      )}
      {selectionError ? (
        <p role="alert" className="drafts-empty">
          {selectionError}
        </p>
      ) : null}
      {selectionDelete ? (
        <dialog
          ref={confirmation}
          className="draft-delete"
          role="alertdialog"
          aria-label={`Delete ${deleteCount} draft${deleteCount === 1 ? "" : "s"}`}
          onCancel={(event) => {
            event.preventDefault();
            closeDelete();
          }}
        >
          <header>
            <h2>
              Delete {deleteCount} draft{deleteCount === 1 ? "" : "s"}?
            </h2>
            <button aria-label="Close" onClick={closeDelete}>
              ×
            </button>
          </header>
          <p>
            Are you sure you want to delete {deleteCount} draft
            {deleteCount === 1 ? "" : "s"}? This cannot be undone.
          </p>
          <div className="draft-delete-actions">
            <button onClick={closeDelete}>Cancel</button>
            <button
              autoFocus
              className="draft-confirm-delete"
              onClick={() => {
                let skipped = false;
                for (const value of visible) {
                  const { channel, thread_ts } = value.saved;
                  const key = ordinaryKey(channel, thread_ts);
                  if (!(key in selectionDelete)) continue;
                  if (
                    value.generation !== selectionDelete[key] ||
                    value.saving ||
                    value.error
                  ) {
                    skipped = true;
                    continue;
                  }
                  drafts.change(channel, "", thread_ts);
                }
                for (const value of compose) {
                  const key = composeKey(value.current.id);
                  if (!(key in selectionDelete)) continue;
                  if (
                    value.generation !== selectionDelete[key] ||
                    value.saving ||
                    value.error
                  ) {
                    skipped = true;
                    continue;
                  }
                  composeDrafts.change(value.current.id, {
                    text: "",
                    blocks: null,
                    deleted: true,
                  });
                }
                if (
                  Object.keys(selectionDelete).some(
                    (key) =>
                      !visible.some(
                        (value) =>
                          ordinaryKey(
                            value.saved.channel,
                            value.saved.thread_ts,
                          ) === key,
                      ) &&
                      !compose.some(
                        (value) => composeKey(value.current.id) === key,
                      ),
                  )
                )
                  skipped = true;
                setSelectionError(
                  skipped
                    ? "Some selected drafts changed or are still saving. Review and select them again before deleting."
                    : "",
                );
                setSelected({});
                setEditing(false);
                closeDelete();
              }}
            >
              Delete
            </button>
          </div>
        </dialog>
      ) : null}
      {deleting ? (
        <dialog
          ref={confirmation}
          className="draft-delete"
          role="alertdialog"
          aria-labelledby="draft-delete-title"
          aria-describedby="draft-delete-body"
          onCancel={(event) => {
            event.preventDefault();
            closeDelete();
          }}
        >
          <header>
            <h2 id="draft-delete-title">Delete draft?</h2>
            <button aria-label="Close" onClick={closeDelete}>
              ×
            </button>
          </header>
          <p id="draft-delete-body">
            Are you sure you want to delete this draft?
          </p>
          <div className="draft-delete-actions">
            <button onClick={closeDelete}>Cancel</button>
            <button
              autoFocus
              className="draft-confirm-delete"
              onClick={() => {
                // Same guards as bulk delete: only the unchanged, settled draft.
                const value =
                  "compose" in deleting
                    ? compose.find(
                        (item) => item.current.id === deleting.compose,
                      )
                    : visible.find(
                        (item) =>
                          item.saved.channel === deleting.draft.channel &&
                          item.saved.thread_ts === deleting.draft.thread_ts,
                      );
                if (
                  !value ||
                  value.generation !== deleting.generation ||
                  value.saving ||
                  value.error
                ) {
                  setSelectionError(
                    "This draft changed or is still saving. Review it before deleting.",
                  );
                } else {
                  setSelectionError("");
                  void ("compose" in deleting
                    ? composeDrafts.discard(
                        deleting.compose,
                        deleting.generation,
                      )
                    : drafts.discard(
                        deleting.draft.channel,
                        deleting.draft.thread_ts,
                        deleting.generation,
                      ));
                }
                closeDelete();
              }}
            >
              Delete Draft
            </button>
          </div>
        </dialog>
      ) : null}
      {!visible.length && !compose.length ? (
        <p className="drafts-empty">
          No drafts. Messages you start writing will appear here.
        </p>
      ) : (
        <ul aria-label="Drafts">
          {rows.map((row) => {
            const stamp = row.updated ? (
              <time
                className="draft-time"
                dateTime={new Date(
                  Math.floor(row.updated / 1000),
                ).toISOString()}
              >
                {draftTime(row.updated, workspace.worldTime)}
              </time>
            ) : null;
            if (row.kind === "draft") {
              const value = row.value;
              const { channel: id, thread_ts: thread } = value.saved;
              const channel = workspace.channels.find(
                (item) => item.id === id,
              )!;
              const busy = Boolean(value.saving) || Boolean(value.error);
              return (
                <li key={ordinaryKey(id, thread)}>
                  {editing ? (
                    <input
                      type="checkbox"
                      aria-label={`Select draft for ${label(channel)}${thread ? " thread" : ""}`}
                      checked={ordinaryKey(id, thread) in selected}
                      disabled={busy}
                      onChange={() =>
                        toggle(ordinaryKey(id, thread), value.generation)
                      }
                    />
                  ) : null}
                  <span className="draft-icon" aria-hidden="true">
                    {channel.is_im || channel.is_mpim ? "@" : "#"}
                  </span>
                  <button
                    className="draft-open"
                    disabled={editing && busy}
                    onClick={() =>
                      editing
                        ? toggle(ordinaryKey(id, thread), value.generation)
                        : onOpen(channel, thread || undefined)
                    }
                  >
                    <strong>
                      {label(channel)}
                      {thread ? " · Thread" : ""}
                    </strong>
                    <span>{value.text}</span>
                  </button>
                  {stamp}
                  <span className="draft-row-actions">
                    <button
                      className="draft-row-delete"
                      aria-label="Delete draft"
                      title="Delete draft"
                      disabled={busy}
                      onClick={() =>
                        setDeleting({
                          draft: { channel: id, thread_ts: thread },
                          generation: value.generation,
                        })
                      }
                    >
                      <TrashIcon />
                    </button>
                    <button
                      className="draft-row-edit"
                      aria-label="Edit draft"
                      title="Edit draft"
                      onClick={() => onOpen(channel, thread || undefined)}
                    >
                      <PencilIcon />
                    </button>
                  </span>
                  <DraftStatus
                    value={value}
                    onRecover={(replace) =>
                      void drafts.recover(id, thread, replace)
                    }
                  />
                </li>
              );
            }
            const value = row.value;
            const draft = value.current;
            const channel = workspace.channels.find(
              (item) => item.id === draft.channel,
            );
            const target = channel
              ? label(channel, false)
              : draft.users
                  .map(
                    (id) =>
                      workspace.users.find((user) => user.id === id)
                        ?.real_name ?? id,
                  )
                  .join(", ") || "No destination";
            const busy = Boolean(value.saving) || Boolean(value.error);
            return (
              <li key={composeKey(draft.id)}>
                {editing ? (
                  <input
                    type="checkbox"
                    aria-label={`Select new message draft for ${target}`}
                    checked={composeKey(draft.id) in selected}
                    disabled={busy}
                    onChange={() =>
                      toggle(composeKey(draft.id), value.generation)
                    }
                  />
                ) : null}
                <span className="draft-icon" aria-hidden="true">
                  {channel && !channel.is_im && !channel.is_mpim
                    ? "#"
                    : channel || draft.users.length
                      ? "@"
                      : "✎"}
                </span>
                <button
                  className="draft-open"
                  aria-label={`Open new message draft for ${target}`}
                  disabled={editing && busy}
                  onClick={() =>
                    editing
                      ? toggle(composeKey(draft.id), value.generation)
                      : onOpenCompose(draft.id)
                  }
                >
                  <strong>{target}</strong>
                  <span>{draft.text}</span>
                </button>
                {stamp}
                <span className="draft-row-actions">
                  <button
                    className="draft-row-delete"
                    aria-label="Delete draft"
                    title="Delete draft"
                    disabled={busy}
                    onClick={() =>
                      setDeleting({
                        compose: draft.id,
                        generation: value.generation,
                      })
                    }
                  >
                    <TrashIcon />
                  </button>
                  <button
                    className="draft-row-edit"
                    aria-label="Edit draft"
                    title="Edit draft"
                    onClick={() => onOpenCompose(draft.id)}
                  >
                    <PencilIcon />
                  </button>
                </span>
                <DraftStatus
                  value={value}
                  onRecover={(replace) =>
                    void composeDrafts.recover(draft.id, replace)
                  }
                />
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

function TrashIcon() {
  return (
    <svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true">
      <path
        fill="currentColor"
        d="M8 2h4a1 1 0 0 1 1 1v1h4v1.5H3V4h4V3a1 1 0 0 1 1-1Zm-3 5h10l-.8 10.1A1 1 0 0 1 13.2 18H6.8a1 1 0 0 1-1-.9L5 7Zm3 2v7h1.5V9H8Zm2.5 0v7H12V9h-1.5Z"
      />
    </svg>
  );
}
function PencilIcon() {
  return (
    <svg viewBox="0 0 20 20" width="16" height="16" aria-hidden="true">
      <path
        fill="currentColor"
        d="M13.6 2.6a2 2 0 0 1 2.8 0l1 1a2 2 0 0 1 0 2.8L7.1 16.7 3 17.9a.7.7 0 0 1-.9-.9l1.2-4.1L13.6 2.6Zm-.4 2.5-8.6 8.6-.7 2.3 2.3-.7 8.6-8.6-1.6-1.6Z"
      />
    </svg>
  );
}

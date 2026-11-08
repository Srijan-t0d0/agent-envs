import { useEffect, useRef, useState } from "react";
import type { Channel, SavedDraft, Workspace } from "./api";
import { DraftStatus, type useDrafts } from "./useDrafts";
import type { useComposeDrafts } from "./useComposeDrafts";
import { ScheduledList, type useScheduled } from "./Scheduling";
import type { ScheduledItem } from "./api";

export function Drafts({
  drafts,
  composeDrafts,
  workspace,
  onOpen,
  onOpenCompose,
  scheduled,
  onEditScheduled,
  onCancelScheduled,
  initialScheduled,
}: {
  drafts: ReturnType<typeof useDrafts>;
  composeDrafts: ReturnType<typeof useComposeDrafts>;
  workspace: Workspace;
  onOpen(channel: Channel, thread?: string): void;
  onOpenCompose(id: string): void;
  scheduled: ReturnType<typeof useScheduled>;
  onEditScheduled(item: ScheduledItem): Promise<void>;
  onCancelScheduled(item: ScheduledItem): Promise<void>;
  initialScheduled?: boolean;
}) {
  const [tab, setTab] = useState<"drafts" | "scheduled">(
    initialScheduled ? "scheduled" : "drafts",
  );
  const [deleting, setDeleting] = useState<
    { draft: SavedDraft } | { compose: string }
  >();
  const [editing, setEditing] = useState(false);
  const [selected, setSelected] = useState<Record<string, number>>({});
  const [selectionDelete, setSelectionDelete] =
    useState<Record<string, number>>();
  const [selectionError, setSelectionError] = useState("");
  const confirmation = useRef<HTMLDialogElement>(null);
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
  if (tab === "scheduled")
    return (
      <section className="drafts-view" aria-label="Drafts & sent">
        <header>
          <h1>Drafts &amp; sent</h1>
        </header>
        <nav className="draft-tabs" aria-label="Outgoing messages">
          <button onClick={() => setTab("drafts")}>
            Drafts ({visible.length + compose.length})
          </button>
          <span aria-current="page">
            Scheduled
            {scheduled.data && !scheduled.error
              ? ` (${scheduled.data.messages.length})`
              : ""}
          </span>
          <button disabled title="Sent view is not implemented">
            Sent
          </button>
        </nav>
        <ScheduledList
          scheduled={scheduled}
          workspace={workspace}
          onEdit={onEditScheduled}
          onCancelDraft={onCancelScheduled}
          onRefresh={async () => {
            await Promise.all([scheduled.refresh(), composeDrafts.refresh()]);
          }}
        />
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
        <nav className="draft-tabs" aria-label="Outgoing messages">
          <span aria-current="page">
            Drafts ({visible.length + compose.length})
          </span>
          <button
            onClick={() => {
              setTab("scheduled");
              void scheduled.refresh().catch(() => {});
            }}
          >
            Scheduled
            {scheduled.data && !scheduled.error
              ? ` (${scheduled.data.messages.length})`
              : ""}
          </button>
          <button disabled title="Sent view is not implemented">
            Sent
          </button>
        </nav>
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
          aria-label="Delete draft"
          onCancel={(event) => {
            event.preventDefault();
            closeDelete();
          }}
        >
          <header>
            <h2>Delete 1 draft?</h2>
            <button aria-label="Close" onClick={closeDelete}>
              ×
            </button>
          </header>
          <p>Are you sure you want to delete 1 draft? This cannot be undone.</p>
          <div className="draft-delete-actions">
            <button onClick={closeDelete}>Cancel</button>
            <button
              autoFocus
              className="draft-confirm-delete"
              onClick={() => {
                if ("compose" in deleting)
                  composeDrafts.change(deleting.compose, {
                    text: "",
                    blocks: null,
                    deleted: true,
                  });
                else
                  drafts.change(
                    deleting.draft.channel,
                    "",
                    deleting.draft.thread_ts,
                  );
                closeDelete();
              }}
            >
              Delete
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
          {visible.map((value) => {
            const { channel: id, thread_ts: thread } = value.saved;
            const channel = workspace.channels.find((item) => item.id === id)!;
            return (
              <li key={JSON.stringify([id, thread])}>
                {editing ? (
                  <input
                    type="checkbox"
                    aria-label={`Select draft for ${label(channel)}${thread ? " thread" : ""}`}
                    checked={ordinaryKey(id, thread) in selected}
                    disabled={Boolean(value.saving) || Boolean(value.error)}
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
                  disabled={
                    editing && (Boolean(value.saving) || Boolean(value.error))
                  }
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
                <button
                  className="draft-row-delete"
                  aria-label={`Delete draft for ${label(channel)}${thread ? " thread" : ""}`}
                  disabled={Boolean(value.saving) || Boolean(value.error)}
                  onClick={() => setDeleting({ draft: value.saved })}
                >
                  Delete draft
                </button>
                <DraftStatus
                  value={value}
                  onRecover={(replace) =>
                    void drafts.recover(id, thread, replace)
                  }
                />
              </li>
            );
          })}
          {compose.map((value) => {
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
                  .join(", ") || "New message";
            return (
              <li key={draft.id}>
                {editing ? (
                  <input
                    type="checkbox"
                    aria-label={`Select new message draft for ${target}`}
                    checked={composeKey(draft.id) in selected}
                    disabled={Boolean(value.saving) || Boolean(value.error)}
                    onChange={() =>
                      toggle(composeKey(draft.id), value.generation)
                    }
                  />
                ) : null}
                <span className="draft-icon" aria-hidden="true">
                  {channel && !channel.is_im && !channel.is_mpim ? "#" : "@"}
                </span>
                <button
                  className="draft-open"
                  aria-label={`Open new message draft for ${target}`}
                  disabled={
                    editing && (Boolean(value.saving) || Boolean(value.error))
                  }
                  onClick={() =>
                    editing
                      ? toggle(composeKey(draft.id), value.generation)
                      : onOpenCompose(draft.id)
                  }
                >
                  <strong>{target}</strong>
                  <span>{draft.text}</span>
                </button>
                <button
                  className="draft-row-delete"
                  aria-label={`Delete new message draft for ${target}`}
                  disabled={Boolean(value.saving) || Boolean(value.error)}
                  onClick={() => setDeleting({ compose: draft.id })}
                >
                  Delete draft
                </button>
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

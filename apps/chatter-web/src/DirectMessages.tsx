import { useEffect, useState } from "react";
import {
  loadHistory,
  type Channel,
  type Message,
  type ReadState,
  type Workspace,
} from "./api";
import { emojify } from "./emoji";
import { Icon } from "./icons";
import { formatDateTime, personName, statusOf } from "./identity-display";
import { plainText } from "./rich-text";
import "./dms.css";

const timeFormat = {
  format: (date: Date) =>
    formatDateTime(date, { month: "short", day: "numeric" }),
};

/** Slack-style "Direct messages" view for the DMs rail item. */
export function DirectMessages({
  workspace,
  unreads,
  dmName,
  onOpen,
  onNew,
}: {
  workspace: Workspace;
  unreads: Record<string, ReadState>;
  dmName(channel: Channel): string;
  onOpen(channel: Channel): void;
  onNew(): void;
}) {
  const [filter, setFilter] = useState("");
  // Batch 6 (H1): Slack's "Unreads" toggle shows only DMs with unread messages.
  const [unreadsOnly, setUnreadsOnly] = useState(false);
  const [latest, setLatest] = useState<Record<string, Message | null>>({});
  const dms = workspace.channels.filter(
    (item) =>
      (item.is_im || item.is_mpim) && item.is_member && !item.is_archived,
  );
  const ids = dms.map((item) => item.id).join(",");
  useEffect(() => {
    const controller = new AbortController();
    for (const dm of dms)
      void loadHistory(dm.id, "", controller.signal)
        .then(({ messages }) =>
          setLatest((current) => ({
            ...current,
            [dm.id]: messages.at(-1) ?? null,
          })),
        )
        .catch(() => {});
    return () => controller.abort();
  }, [ids]);
  const userName = (id: string) =>
    personName(workspace.users.find((u) => u.id === id)) ?? id;
  const preview = (message: Message | null | undefined) => {
    if (!message || message.deleted) return "";
    const body = message.blocks?.length
      ? plainText(message.blocks, {
          user: (id) => `@${userName(id)}`,
          channel: (id) =>
            `#${workspace.channels.find((c) => c.id === id)?.name ?? id}`,
        })
      : message.text.replace(
          /<@([A-Z0-9]+)>/g,
          (_, id: string) => `@${userName(id)}`,
        );
    const who =
      message.user === workspace.userId ? "You" : userName(message.user);
    return `${who}: ${emojify(body).replace(/\s+/g, " ").trim()}`;
  };
  const rows = dms
    .map((channel) => ({
      channel,
      name: dmName(channel),
      message: latest[channel.id],
    }))
    .filter((row) =>
      row.name.toLowerCase().includes(filter.trim().toLowerCase()),
    )
    .filter(
      (row) => !unreadsOnly || (unreads[row.channel.id]?.unread_count ?? 0) > 0,
    )
    .sort(
      (a, b) =>
        Number(b.message?.ts ?? 0) - Number(a.message?.ts ?? 0) ||
        a.name.localeCompare(b.name),
    );
  return (
    <div className="people-view dms-view">
      <header className="dms-header">
        <h1>Direct messages</h1>
        <button type="button" onClick={onNew}>
          <Icon name="compose" /> New message
        </button>
      </header>
      <div className="dms-search">
        <input
          type="search"
          aria-label="Find a DM"
          placeholder="Find a DM"
          value={filter}
          onChange={(event) => setFilter(event.target.value)}
        />
        <label className="dms-unreads">
          <input
            type="checkbox"
            role="switch"
            aria-checked={unreadsOnly}
            checked={unreadsOnly}
            onChange={(event) => setUnreadsOnly(event.target.checked)}
          />
          Unreads
        </label>
      </div>
      {!rows.length ? (
        <p className="dms-empty">
          {unreadsOnly
            ? "You’re all caught up. No unread direct messages."
            : filter.trim()
              ? "No direct messages match your search."
              : "No direct messages yet."}
        </p>
      ) : null}
      <ul className="dms-list" aria-label="Direct messages list">
        {rows.map(({ channel, name, message }) => {
          const unread = unreads[channel.id]?.unread_count ?? 0;
          const otherId = channel.is_im
            ? (channel.members?.find((id) => id !== workspace.userId) ??
              workspace.userId)
            : undefined;
          const status = statusOf(
            workspace.users.find((u) => u.id === otherId),
          );
          const text = preview(message);
          return (
            <li key={channel.id}>
              <button
                type="button"
                className={unread ? "dms-row is-unread" : "dms-row"}
                aria-label={`${name}${unread ? `, ${unread} unread` : ""}${text ? `. ${text}` : ""}`}
                onClick={() => onOpen(channel)}
              >
                <span className="dms-avatar" aria-hidden="true">
                  {channel.is_mpim
                    ? (channel.members?.length ?? "")
                    : name.slice(0, 1).toUpperCase()}
                </span>
                <span className="dms-name">
                  {name}
                  {status ? (
                    <span className="status-emoji" title={status.text}>
                      {" "}
                      {status.emoji}
                    </span>
                  ) : null}
                </span>
                {message && !message.deleted ? (
                  <time>
                    {timeFormat.format(
                      new Date(Number(message.ts.split(".")[0]) * 1000),
                    )}
                  </time>
                ) : null}
                <span className="dms-preview">{text || "No messages yet"}</span>
                {unread ? <span className="unread-badge">{unread}</span> : null}
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/** Placeholder for the "Agents & tools" rail item (not part of this slice). */
export function AgentsAndTools() {
  return (
    <div className="people-view dms-view">
      <header className="dms-header">
        <h1>Agents &amp; tools</h1>
      </header>
      <div className="agents-placeholder" role="status">
        <Icon name="apps" />
        <p>
          <strong>
            Agents &amp; tools aren’t available in this workspace yet.
          </strong>
        </p>
        <p>
          Apps, workflows and AI agents will appear here when this slice
          supports them.
        </p>
      </div>
    </div>
  );
}

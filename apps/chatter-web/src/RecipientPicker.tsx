import { useRef, useState } from "react";
import type { BootstrapUser, Channel } from "./api";
import "./recipient-picker.css";

type Props = {
  users: BootstrapUser[];
  channels: Channel[];
  recentChannels: string[];
  currentUserId: string;
  recipients: string[];
  target: string | undefined;
  busy: boolean;
  groupName: string;
  onGroupName(name: string): void;
  canName: boolean;
  onChange(ids: string[], target?: string): void;
};

export function RecipientPicker({
  users,
  channels,
  recentChannels,
  currentUserId,
  recipients,
  target,
  busy,
  groupName,
  onGroupName,
  canName,
  onChange,
}: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const [expanded, setExpanded] = useState(true);
  const name = (id: string) => {
    const user = users.find((item) => item.id === id);
    return user?.display_name.trim() || user?.real_name || id;
  };
  const label = (channel: Channel) =>
    channel.is_im || channel.is_mpim
      ? channel.group_display_name ||
        channel.members
          ?.filter((id) => id !== currentUserId)
          .map(name)
          .join(", ") ||
        name(currentUserId)
      : `#${channel.name}`;
  const selected = channels.find((channel) => channel.id === target);
  const selectedDm = selected && (selected.is_im || selected.is_mpim);
  const ids = selectedDm
    ? (selected.members?.filter(
        (id) => id !== currentUserId || selected.members?.length === 1,
      ) ?? [])
    : recipients;
  const term = query.trim().toLowerCase().replace(/^#/, "");
  const people = users
    .filter(
      (user) =>
        !user.deleted &&
        !ids.includes(user.id) &&
        `${user.display_name} ${user.real_name} ${user.name}`
          .toLowerCase()
          .includes(term),
    )
    .map((user) => ({
      id: user.id,
      label: name(user.id),
      kind: "person" as const,
      app: user.is_bot,
    }));
  const conversations = channels
    .filter(
      (channel) =>
        !channel.is_archived &&
        (channel.is_member ||
          (!channel.is_private && !channel.is_im && !channel.is_mpim)) &&
        channel.id !== target &&
        `${label(channel)} ${channel.members?.map(name).join(" ") ?? ""}`
          .toLowerCase()
          .includes(term),
    )
    .sort((a, b) => {
      const rank = (id: string) => {
        const index = recentChannels.indexOf(id);
        return index < 0 ? Number.MAX_SAFE_INTEGER : index;
      };
      return rank(a.id) - rank(b.id) || label(a).localeCompare(label(b));
    })
    .map((channel) => ({
      id: channel.id,
      label: label(channel),
      kind: "conversation" as const,
      app: false,
    }));
  const matches =
    ids.length || selectedDm
      ? people
      : term
        ? [...people, ...conversations]
        : [
            ...conversations.filter((item) => recentChannels.includes(item.id)),
            ...people,
            ...conversations.filter(
              (item) => !recentChannels.includes(item.id),
            ),
          ];
  function select(item: (typeof matches)[number]) {
    if (busy) return;
    if (item.kind === "conversation") onChange([], item.id);
    else if (ids.length < 8) onChange([...ids, item.id]);
    setQuery("");
    setActive(0);
    setExpanded(false);
    input.current?.blur();
  }
  function remove(id?: string) {
    onChange(id ? ids.filter((recipient) => recipient !== id) : []);
    setActive(0);
    setExpanded(true);
    input.current?.focus();
  }
  return (
    <div className="recipient-picker">
      <div className="recipient-line">
        <span>To:</span>
        <div className="recipient-input">
          {selected && !selectedDm ? (
            <span className="recipient-chip">
              {label(selected)}
              <button
                type="button"
                aria-label={`Remove ${label(selected)}`}
                disabled={busy}
                onClick={() => remove()}
              >
                ×
              </button>
            </span>
          ) : null}
          {ids.map((id) => (
            <span className="recipient-chip" key={id}>
              <span className="recipient-avatar">
                {name(id).slice(0, 1).toUpperCase()}
              </span>
              {name(id)}
              <button
                type="button"
                aria-label={`Remove ${name(id)}`}
                disabled={busy}
                onClick={() => remove(id)}
              >
                ×
              </button>
            </span>
          ))}
          {!selected || selectedDm ? (
            <input
              ref={input}
              autoFocus
              role="combobox"
              aria-label="To:"
              aria-expanded={expanded}
              aria-controls="recipient-suggestions"
              aria-activedescendant={
                expanded && matches[active]
                  ? `recipient-${matches[active].id}`
                  : undefined
              }
              autoComplete="off"
              placeholder={ids.length ? "" : "Search people and channels"}
              value={query}
              readOnly={busy}
              aria-disabled={busy}
              onFocus={() => setExpanded(true)}
              onClick={() => setExpanded(true)}
              onBlur={() => setExpanded(false)}
              onChange={(event) => {
                setQuery(event.target.value);
                setActive(0);
                setExpanded(true);
              }}
              onKeyDown={(event) => {
                if (busy) return;
                if (event.key === "Escape") {
                  setExpanded(false);
                  event.stopPropagation();
                } else if (event.key === "ArrowDown" && matches.length) {
                  event.preventDefault();
                  setExpanded(true);
                  setActive(expanded ? (active + 1) % matches.length : 0);
                } else if (event.key === "ArrowUp" && matches.length) {
                  event.preventDefault();
                  setExpanded(true);
                  setActive(
                    expanded
                      ? (active - 1 + matches.length) % matches.length
                      : matches.length - 1,
                  );
                } else if (
                  event.key === "Enter" &&
                  expanded &&
                  matches[active]
                ) {
                  event.preventDefault();
                  select(matches[active]);
                } else if (event.key === "Backspace" && !query && ids.length) {
                  event.preventDefault();
                  remove(ids[ids.length - 1]);
                }
              }}
            />
          ) : null}
        </div>
      </div>
      {canName &&
      new Set([...ids, currentUserId]).size > 2 &&
      users.filter(
        (user) => new Set([...ids, currentUserId]).has(user.id) && !user.is_bot,
      ).length >= 2 ? (
        <label className="recipient-line">
          <span>Name:</span>
          <input
            aria-label="Name this group DM (optional)"
            placeholder="Name the conversation (optional)"
            value={groupName}
            onChange={(event) => onGroupName(event.target.value)}
            maxLength={80}
            disabled={busy}
          />
        </label>
      ) : null}
      {expanded && (!selected || selectedDm) && !busy && ids.length < 8 ? (
        <div
          id="recipient-suggestions"
          role="listbox"
          aria-label="Recipients"
          className="recipient-suggestions"
        >
          {matches.map((item, index) => (
            <div
              key={`${item.kind}-${item.id}`}
              id={`recipient-${item.id}`}
              role="option"
              aria-label={
                item.kind === "conversation"
                  ? `Conversation: ${item.label}`
                  : item.label
              }
              aria-selected={index === active}
              className={
                index === active
                  ? "recipient-option active"
                  : "recipient-option"
              }
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => select(item)}
            >
              <span className="recipient-avatar">
                {item.kind === "conversation" && item.label.startsWith("#")
                  ? "#"
                  : item.label.slice(0, 1).toUpperCase()}
              </span>
              {item.label}
              {item.app ? " · APP" : ""}
            </div>
          ))}
          {!matches.length ? <p role="status">No people found.</p> : null}
        </div>
      ) : null}
    </div>
  );
}

import { useEffect, useRef, useState } from "react";
import type { Channel, Message, Workspace } from "./api";
import { Icon } from "./icons";
import { plainText, type RichBlocks, type RichInline } from "./rich-text";
import { emojify } from "./emoji";
import "./sent.css";

type SentItem = {
  channel_id: string;
  thread_ts: string | null;
  message: Message;
};
type SentPage = {
  messages: SentItem[];
  next_cursor: string | null;
  world_time: number;
  timezone: { name: string; label: string; offset: number };
};
export type SentProps = {
  load(cursor?: string, signal?: AbortSignal): Promise<SentPage>;
  workspace: Workspace;
  onOpen(channel: Channel, thread?: string, message?: string): void;
  onMissingChannels(signal: AbortSignal): void;
};

function dateParts(epoch: number, zone: string) {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: zone,
    year: "numeric",
    month: "long",
    day: "numeric",
  }).formatToParts(new Date(epoch));
  const get = (type: string) =>
    parts.find((part) => part.type === type)?.value ?? "";
  return {
    key: `${get("year")}-${get("month")}-${get("day")}`,
    year: get("year"),
    month: get("month"),
    day: Number(get("day")),
  };
}
function dayLabel(epoch: number, clock: SentPage) {
  const day = dateParts(epoch, clock.timezone.name);
  const today = dateParts(clock.world_time * 1000, clock.timezone.name);
  if (day.key === today.key) return "Today";
  // Subtract a calendar day, not 24 hours in the actor's time zone (DST).
  const todayDate = new Date(
    `${today.month} ${today.day}, ${today.year} 00:00:00 UTC`,
  );
  todayDate.setUTCDate(todayDate.getUTCDate() - 1);
  const yesterday = dateParts(todayDate.getTime(), "UTC");
  if (day.key === yesterday.key) return "Yesterday";
  const n = day.day;
  const suffix =
    n % 100 >= 11 && n % 100 <= 13
      ? "th"
      : n % 10 === 1
        ? "st"
        : n % 10 === 2
          ? "nd"
          : n % 10 === 3
            ? "rd"
            : "th";
  return `${day.month} ${n}${suffix}, ${day.year}`;
}
function preview(message: Message, workspace: Workspace) {
  if (message.deleted) return "";
  const body =
    !message.text.trim() && !message.blocks?.length && message.forward_snapshot
      ? message.forward_snapshot
      : message;
  const link = body === message ? message.message_link : null;
  const inline = (item: RichInline): RichInline => {
    if (item.type === "user") {
      const user = workspace.users.find((value) => value.id === item.user_id);
      return user
        ? {
            type: "text",
            text: `@${user.display_name || user.real_name || user.name}`,
          }
        : item;
    }
    if (item.type === "channel") {
      const channel = workspace.channels.find(
        (value) => value.id === item.channel_id,
      );
      return channel ? { type: "text", text: `#${channel.name}` } : item;
    }
    if (item.type === "link" && link && item.url === link.permalink)
      return { type: "text", text: link.label };
    return item;
  };
  const blocks: RichBlocks | null | undefined = body.blocks?.map((block) =>
    block.type !== "rich_text"
      ? block
      : {
          ...block,
          elements: block.elements.map((element) =>
            element.type === "rich_text_list"
              ? {
                  ...element,
                  elements: element.elements.map((section) => ({
                    ...section,
                    elements: section.elements.map(inline),
                  })),
                }
              : { ...element, elements: element.elements.map(inline) },
          ),
        },
  );
  let text = blocks?.length ? plainText(blocks) : body.text;
  if (link?.permalink) text = text.split(link.permalink).join(link.label);
  return emojify(text).replace(/\s+/g, " ").trim();
}
function contextKey(item: SentItem) {
  return JSON.stringify([item.channel_id, item.message.ts]);
}
function channelLabel(channel: Channel, workspace: Workspace) {
  if (!channel.is_im && !channel.is_mpim) return `#${channel.name}`;
  if (channel.group_display_name) return channel.group_display_name;
  const members =
    channel.members?.filter((id) => id !== workspace.userId) ?? [];
  const ids = members.length
    ? members
    : channel.members?.includes(workspace.userId)
      ? [workspace.userId]
      : [];
  if (!ids.length) return channel.is_mpim ? "Group message" : "Direct message";
  return ids
    .map((id) => {
      const user = workspace.users.find((value) => value.id === id);
      return (
        user?.real_name ||
        user?.profile?.display_name ||
        user?.name ||
        "Unknown member"
      );
    })
    .join(", ");
}

export function Sent({
  load,
  workspace,
  onOpen,
  onMissingChannels,
}: SentProps) {
  const [page, setPage] = useState<SentPage>();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [banner, setBanner] = useState(true);
  const request = useRef<AbortController | null>(null);
  const failedCursor = useRef<string | undefined>(undefined);
  const refreshMissing = useRef(onMissingChannels);
  refreshMissing.current = onMissingChannels;
  const missing = JSON.stringify(
    page?.messages
      .filter(
        (item) =>
          !workspace.channels.some((channel) => channel.id === item.channel_id),
      )
      .map((item) => item.channel_id) ?? [],
  );

  useEffect(() => {
    if (missing === "[]") return;
    const controller = new AbortController();
    refreshMissing.current(controller.signal);
    return () => controller.abort();
  }, [missing]);

  useEffect(() => {
    const controller = new AbortController();
    request.current = controller;
    setLoading(true);
    setError(false);
    failedCursor.current = undefined;
    void load(undefined, controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) setPage(result);
      })
      .catch(() => {
        if (!controller.signal.aborted) setError(true);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => request.current?.abort();
  }, [load]);

  function fetchPage(cursor?: string) {
    if (loading) return;
    const controller = new AbortController();
    request.current?.abort();
    request.current = controller;
    failedCursor.current = cursor;
    setLoading(true);
    setError(false);
    void load(cursor, controller.signal)
      .then((result) => {
        if (controller.signal.aborted) return;
        setPage((previous) => {
          if (!cursor || !previous) return result;
          const merged = new Map(
            previous.messages.map((item) => [contextKey(item), item]),
          );
          for (const item of result.messages) {
            const key = contextKey(item);
            const old = merged.get(key);
            if (!old || Number(item.message.ts) > Number(old.message.ts))
              merged.set(key, item);
          }
          return {
            ...result,
            messages: [...merged.values()].sort(
              (a, b) => Number(b.message.ts) - Number(a.message.ts),
            ),
          };
        });
      })
      .catch(() => {
        if (!controller.signal.aborted) setError(true);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
  }

  let previousDay = "";
  return (
    <div className="sent-view" aria-label="Sent messages">
      {banner ? (
        <div className="sent-banner">
          <div>
            <strong>All your outgoing messages</strong>
            <p>
              Everything you send, draft, and schedule can now be found here.
            </p>
          </div>
          <button
            type="button"
            className="sent-dismiss"
            aria-label="Dismiss notification"
            onClick={() => setBanner(false)}
          >
            ×
          </button>
        </div>
      ) : null}
      {error ? (
        <div className="sent-status" role="alert">
          Could not load sent messages.{" "}
          <button type="button" onClick={() => fetchPage(failedCursor.current)}>
            Retry
          </button>
        </div>
      ) : null}
      {loading && !page ? (
        <p className="sent-status" role="status">
          Loading sent messages…
        </p>
      ) : null}
      {page && !page.messages.length && !loading && !error ? (
        <p className="sent-status">No sent messages.</p>
      ) : null}
      {page?.messages.map((item) => {
        const timestamp = Number(item.message.ts) * 1000;
        const day = dateParts(timestamp, page.timezone.name).key;
        const heading = day !== previousDay ? dayLabel(timestamp, page) : null;
        previousDay = day;
        const channel = workspace.channels.find(
          (value) => value.id === item.channel_id,
        );
        const label = channel
          ? channelLabel(channel, workspace)
          : "Unavailable conversation";
        const isDm = Boolean(channel?.is_im || channel?.is_mpim);
        return (
          <div className="sent-entry" key={contextKey(item)}>
            {heading ? <h2 className="sent-day">{heading}</h2> : null}
            <button
              type="button"
              className="sent-row"
              disabled={!channel}
              title={!channel ? "Reload to refresh the workspace." : undefined}
              onClick={() =>
                channel &&
                onOpen(channel, item.thread_ts ?? undefined, item.message.ts)
              }
            >
              <span
                className={`sent-icon${isDm && !channel?.is_mpim ? " sent-avatar" : ""}`}
                aria-hidden="true"
              >
                {isDm && !channel?.is_mpim ? (
                  label.slice(0, 1).toUpperCase()
                ) : (
                  <Icon
                    name={
                      isDm ? "people" : channel?.is_private ? "lock" : "hash"
                    }
                  />
                )}
              </span>
              <span className="sent-content">
                <strong className="sent-title">
                  {item.thread_ts ? "Thread in " : ""}
                  {channel && !isDm && !channel.is_private ? (
                    <>
                      <Icon name="hash" />
                      <span className="sr-only">#</span>
                      {channel.name}
                    </>
                  ) : (
                    label
                  )}
                  {channel?.is_archived ? " (archived)" : ""}
                </strong>
                <span className="sent-preview">
                  {channel
                    ? preview(item.message, workspace)
                    : "Reload to refresh the workspace."}
                </span>
              </span>
              <time
                className="sent-time"
                dateTime={new Date(timestamp).toISOString()}
              >
                {new Intl.DateTimeFormat("en-US", {
                  timeZone: page.timezone.name,
                  hour: "numeric",
                  minute: "2-digit",
                  hour12: true,
                }).format(new Date(timestamp))}
              </time>
            </button>
          </div>
        );
      })}
      {page?.next_cursor && !error ? (
        <div className="sent-more">
          <button
            type="button"
            disabled={loading}
            onClick={() => fetchPage(page.next_cursor ?? undefined)}
          >
            {loading ? "Loading…" : "Load more"}
          </button>
        </div>
      ) : null}
    </div>
  );
}

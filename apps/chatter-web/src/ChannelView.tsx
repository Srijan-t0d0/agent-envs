import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { loadHistory, type Channel, type Message, type User } from "./api";
import { Icon, Unavailable } from "./icons";

type Props = {
  channel: Channel;
  users: User[];
  composer: {
    draft: string;
    pending: boolean;
    error: string;
    confirmed: Message[];
  };
  onDraft(text: string): void;
  onSend(): void;
};
const timeFormat = new Intl.DateTimeFormat("en-US", {
  hour: "numeric",
  minute: "2-digit",
});
const dayFormat = new Intl.DateTimeFormat("en-US", {
  month: "long",
  day: "numeric",
  year: "numeric",
});
function dateOf(ts: string): Date {
  return new Date(Number(ts.split(".")[0]) * 1000);
}
function microseconds(ts: string): bigint {
  return BigInt(ts.replace(".", ""));
}

export function ChannelView({
  channel,
  users,
  composer,
  onDraft,
  onSend,
}: Props) {
  const [history, setHistory] = useState<{
    messages: Message[];
    hasMore: boolean;
  }>();
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const timeline = useRef<HTMLElement>(null);
  const editor = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    let active = true;
    setHistory(undefined);
    setError("");
    loadHistory(channel.id)
      .then((result) => {
        if (active) setHistory(result);
      })
      .catch((reason: unknown) => {
        if (active)
          setError(
            reason instanceof Error ? reason.message : "History unavailable.",
          );
      });
    // A late response must not update a different channel or an unmounted view.
    return () => {
      active = false;
    };
  }, [channel.id, attempt]);
  const byTimestamp = new Map((history?.messages ?? []).map((m) => [m.ts, m]));
  if (history)
    for (const posted of composer.confirmed) byTimestamp.set(posted.ts, posted);
  const messages = [...byTimestamp.values()].sort((a, b) =>
    microseconds(a.ts) < microseconds(b.ts)
      ? -1
      : microseconds(a.ts) > microseconds(b.ts)
        ? 1
        : 0,
  );
  const lastTs = messages.at(-1)?.ts;
  useEffect(() => {
    if (timeline.current)
      timeline.current.scrollTop = timeline.current.scrollHeight;
  }, [lastTs]);
  useEffect(() => {
    if (!composer.pending && composer.confirmed.length) editor.current?.focus();
  }, [composer.pending, composer.confirmed.length]);
  const writable =
    Boolean(history) && channel.is_member && !channel.is_archived;
  function onKey(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (
      event.key === "Enter" &&
      !event.shiftKey &&
      !event.nativeEvent.isComposing
    ) {
      event.preventDefault();
      if (writable && !composer.pending) onSend();
    }
  }
  return (
    <>
      <header className="channel-header">
        <Unavailable name="Star channel">
          <Icon name="star" />
        </Unavailable>
        <h1>
          <Icon name={channel.is_private ? "lock" : "hash"} />
          {channel.name}
        </h1>
        <div className="channel-header-tools">
          <span
            className="member-count"
            aria-label={`${channel.num_members} members`}
          >
            <Icon name="people" />
            {channel.num_members}
          </span>
          <Unavailable name="Huddle">
            <Icon name="headphones" />
            <span>Huddle</span>
          </Unavailable>
          <Unavailable name="Channel notifications">
            <Icon name="bell" />
          </Unavailable>
          <Unavailable name="Search channel">
            <Icon name="search" />
          </Unavailable>
          <Unavailable name="Channel actions">
            <Icon name="more" />
          </Unavailable>
        </div>
      </header>
      <div className="channel-tabs">
        <span className="messages-tab">
          <Icon name="chat" />
          Messages
        </span>
        <Unavailable name="Add canvas">
          <Icon name="files" />
          Add canvas
        </Unavailable>
        <Unavailable name="Add channel tab">
          <Icon name="plus" />
        </Unavailable>
      </div>
      <section
        ref={timeline}
        className="timeline"
        aria-label={`Messages in #${channel.name}`}
        aria-busy={!history && !error}
      >
        {!history && !error ? (
          <div className="history-loading" role="status">
            <span />
            <span />
            <span />
            Loading messages…
          </div>
        ) : null}
        {error ? (
          <div className="state-panel">
            <p role="alert">Could not load this channel: {error}</p>
            <button onClick={() => setAttempt((n) => n + 1)}>
              Reload history
            </button>
          </div>
        ) : null}
        {history?.hasMore ? (
          <p className="history-limit">
            Showing the latest 100 messages. Loading older history is not
            available.
          </p>
        ) : null}
        {history && !messages.length ? (
          <div className="empty-channel">
            <h2>
              <Icon name="hash" />
              {channel.name}
            </h2>
            <p>
              This channel has no messages yet. Write the first message below.
            </p>
          </div>
        ) : null}
        {history && messages.length ? (
          <ol className="message-list">
            {messages.map((message, index) => {
              const author = users.find((u) => u.id === message.user);
              const name = author?.real_name || author?.name || "Unknown user";
              const previous = messages[index - 1];
              const date = dateOf(message.ts);
              const day = dayFormat.format(date);
              const startsDay =
                !previous || dayFormat.format(dateOf(previous.ts)) !== day;
              const grouped =
                previous &&
                !startsDay &&
                previous.user === message.user &&
                microseconds(message.ts) - microseconds(previous.ts) <
                  300_000_000n;
              return (
                <li
                  key={message.ts}
                  className={grouped ? "message-grouped" : "message-item"}
                >
                  {startsDay ? (
                    <div className="day-divider">
                      <span>{day}</span>
                    </div>
                  ) : null}
                  <article
                    className="message-row"
                    data-message-ts={message.ts}
                    tabIndex={0}
                    aria-label={`Message from ${name}, ${timeFormat.format(date)}. Message actions are unavailable.`}
                  >
                    {!grouped ? (
                      <>
                        <div
                          className={`avatar avatar-${users.findIndex((u) => u.id === message.user) % 5}`}
                          aria-hidden="true"
                        >
                          {name
                            .split(" ")
                            .map((s) => s[0])
                            .slice(0, 2)
                            .join("")}
                        </div>
                        <div className="message-meta">
                          <strong>{name}</strong>
                          {author?.is_bot ? (
                            <span className="bot-badge">APP</span>
                          ) : null}
                          <time
                            dateTime={date.toISOString()}
                            title={date.toLocaleString("en-US")}
                          >
                            {timeFormat.format(date)}
                          </time>
                        </div>
                      </>
                    ) : (
                      <time
                        className="grouped-time"
                        dateTime={date.toISOString()}
                      >
                        {timeFormat.format(date)}
                      </time>
                    )}
                    <p className="message-text">{message.text}</p>
                    <div
                      className="message-actions"
                      role="group"
                      aria-label="Unavailable message actions"
                    >
                      <Unavailable name="Add reaction">
                        <Icon name="emoji" />
                      </Unavailable>
                      <Unavailable name="Reply in thread">
                        <Icon name="chat" />
                      </Unavailable>
                      <Unavailable name="Forward message">
                        <Icon name="forward" />
                      </Unavailable>
                      <Unavailable name="Add to-do">
                        <Icon name="todo" />
                      </Unavailable>
                      <Unavailable name="More message actions">
                        <Icon name="more" />
                      </Unavailable>
                    </div>
                  </article>
                </li>
              );
            })}
          </ol>
        ) : null}
      </section>
      <div className="composer-area">
        {composer.error ? (
          <p className="send-error" role="alert">
            {composer.error}
          </p>
        ) : null}
        <form
          className={`composer${composer.pending ? " is-sending" : ""}`}
          onSubmit={(event) => {
            event.preventDefault();
            if (writable && !composer.pending) onSend();
          }}
        >
          <div className="formatting-tools" aria-label="Formatting unavailable">
            {[
              "Bold",
              "Italic",
              "Underline",
              "Strikethrough",
              "Paragraph",
              "Link",
              "Ordered list",
              "Bulleted list",
              "Blockquote",
              "Code",
              "Code block",
            ].map((label, i) => (
              <Unavailable key={label} name={label}>
                <span className={`format-${i}`}>
                  {
                    ["B", "I", "U", "S", "¶", "↗", "☷", "☰", "❞", "‹/›", "▣"][
                      i
                    ]
                  }
                </span>
              </Unavailable>
            ))}
          </div>
          <textarea
            ref={editor}
            aria-label={`Message #${channel.name}`}
            placeholder={`Message #${channel.name}`}
            value={composer.draft}
            onChange={(event) => onDraft(event.target.value)}
            onKeyDown={onKey}
            disabled={!writable || composer.pending}
            rows={1}
            aria-describedby="composer-help"
          />
          <div className="composer-actions">
            <Unavailable name="Attach">
              <Icon name="plus" />
            </Unavailable>
            <span className="plain-text-badge" title="Plain text only">
              Aa
            </span>
            <Unavailable name="Emoji">
              <Icon name="emoji" />
            </Unavailable>
            <Unavailable name="Mention someone">@</Unavailable>
            <span className="composer-action-space" />
            <button
              className="send-button"
              type="submit"
              aria-label="Send message"
              disabled={!writable || !composer.draft.trim() || composer.pending}
            >
              <Icon name="send" />
            </button>
            <Unavailable name="Schedule message">
              <Icon name="chevron" />
            </Unavailable>
          </div>
        </form>
        <p id="composer-help" className="composer-help">
          {composer.pending ? (
            <span role="status">Sending…</span>
          ) : !channel.is_member ? (
            "Join actions are unavailable. You cannot post in this channel."
          ) : (
            <>
              <strong>Enter</strong> to send · <strong>Shift + Enter</strong>{" "}
              for a new line · Plain text only
            </>
          )}
        </p>
      </div>
    </>
  );
}

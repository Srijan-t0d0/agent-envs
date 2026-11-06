import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type KeyboardEvent,
} from "react";
import { loadHistory, type Channel, type Message, type User } from "./api";
import {
  ReactionChips,
  ReactionPicker,
  type ReactionControls,
} from "./Reactions";
import { Icon, Unavailable } from "./icons";
import { ThreadView } from "./ThreadView";

type Props = {
  channel: Channel;
  users: User[];
  reactionControls(message: Message): ReactionControls;
  reactionReadEpoch(): number;
  onReactionRead(messages: Message[], epoch: number): void;
  composer: {
    draft: string;
    pending: boolean;
    error: string;
    confirmed: Message[];
  };
  onDraft(text: string): void;
  onSend(): void;
  threadParent(ts: string): Message | undefined;
  onThreadParent(parent: Message): void;
  threadComposer(ts: string): Props["composer"];
  onThreadDraft(ts: string, text: string): void;
  onThreadSend(ts: string): void;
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
  reactionControls,
  reactionReadEpoch,
  onReactionRead,
  composer,
  onDraft,
  onSend,
  threadParent,
  onThreadParent,
  threadComposer,
  onThreadDraft,
  onThreadSend,
}: Props) {
  const reactionRead = useRef({ reactionReadEpoch, onReactionRead });
  reactionRead.current = { reactionReadEpoch, onReactionRead };
  const [thread, setThread] = useState<string>();
  const threadOpener = useRef<HTMLElement>(null);
  function openThread(ts: string, opener: HTMLElement) {
    threadOpener.current = opener;
    setThread(ts);
  }
  function closeThread() {
    setThread(undefined);
    threadOpener.current?.focus({ preventScroll: true });
  }
  const [history, setHistory] = useState<{
    messages: Message[];
    hasMore: boolean;
    nextCursor: string;
  }>();
  const [olderLoading, setOlderLoading] = useState(false);
  const [olderError, setOlderError] = useState("");
  const controller = useRef<AbortController>(null);
  const seenCursors = useRef(new Set<string>());
  const anchor = useRef<{ ts: string; top: number } | null>(null);
  const loadingOlder = useRef(false);
  const previousScroll = useRef(0);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const timeline = useRef<HTMLElement>(null);
  const editor = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    let active = true;
    const abort = new AbortController();
    controller.current = abort;
    seenCursors.current = new Set();
    setHistory(undefined);
    setError("");
    const reactionEpoch = reactionRead.current.reactionReadEpoch();
    loadHistory(channel.id, "", abort.signal)
      .then((result) => {
        if (active) {
          if (result.nextCursor) seenCursors.current.add(result.nextCursor);
          reactionRead.current.onReactionRead(result.messages, reactionEpoch);
          setHistory(result);
        }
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
      abort.abort();
    };
  }, [channel.id, attempt]);
  async function loadOlder() {
    if (!history?.nextCursor || loadingOlder.current) return;
    const signal = controller.current?.signal;
    const seen = new Set(seenCursors.current);
    const existing = new Set(history.messages.map((message) => message.ts));
    const reactionEpoch = reactionRead.current.reactionReadEpoch();
    let cursor = history.nextCursor;
    loadingOlder.current = true;
    setOlderLoading(true);
    setOlderError("");
    try {
      let result;
      do {
        result = await loadHistory(channel.id, cursor, signal);
        if (signal?.aborted) return;
        if (result.nextCursor && seen.has(result.nextCursor))
          throw new Error("The server repeated a history page.");
        if (result.nextCursor) seen.add(result.nextCursor);
        cursor = result.nextCursor;
      } while (
        cursor &&
        !result.messages.some((message) => !existing.has(message.ts))
      );
      seenCursors.current = seen;
      reactionRead.current.onReactionRead(result.messages, reactionEpoch);
      const container = timeline.current;
      const visible =
        container &&
        [...container.querySelectorAll<HTMLElement>("[data-message-ts]")].find(
          (row) =>
            row.getBoundingClientRect().bottom >
            container.getBoundingClientRect().top,
        );
      if (visible)
        anchor.current = {
          ts: visible.dataset.messageTs!,
          top: visible.getBoundingClientRect().top,
        };
      setHistory(
        (current) =>
          current && {
            ...result,
            messages: [...current.messages, ...result.messages],
          },
      );
    } catch (reason: unknown) {
      if (!signal?.aborted)
        setOlderError(
          reason instanceof Error ? reason.message : "History unavailable.",
        );
    } finally {
      if (!signal?.aborted) {
        loadingOlder.current = false;
        setOlderLoading(false);
      }
    }
  }
  useLayoutEffect(() => {
    if (!anchor.current || !timeline.current) return;
    const row = [
      ...timeline.current.querySelectorAll<HTMLElement>("[data-message-ts]"),
    ].find((item) => item.dataset.messageTs === anchor.current?.ts);
    if (row)
      timeline.current.scrollTop +=
        row.getBoundingClientRect().top - anchor.current.top;
    anchor.current = null;
  }, [history]);
  const byTimestamp = new Map((history?.messages ?? []).map((m) => [m.ts, m]));
  if (history)
    for (const posted of composer.confirmed)
      if (!byTimestamp.has(posted.ts)) byTimestamp.set(posted.ts, posted);
  for (const [ts, message] of byTimestamp) {
    const parent = threadParent(ts);
    if (parent && (parent.reply_count ?? 0) >= (message.reply_count ?? 0))
      byTimestamp.set(ts, {
        ...message,
        reply_count: parent.reply_count,
        thread_ts: parent.thread_ts,
      });
  }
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
    const container = timeline.current;
    if (
      history?.nextCursor &&
      !olderLoading &&
      !olderError &&
      container &&
      container.scrollHeight <= container.clientHeight
    )
      void loadOlder();
  }, [history, olderLoading, olderError]);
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
      <div className="channel-body">
        <div className="channel-column">
          <section
            ref={timeline}
            className="timeline"
            aria-label={`Messages in #${channel.name}`}
            aria-busy={(!history && !error) || olderLoading}
            onScroll={(event) => {
              const top = event.currentTarget.scrollTop;
              if (top <= 100 && top < previousScroll.current && !olderError)
                void loadOlder();
              previousScroll.current = top;
            }}
            onWheel={(event) => {
              if (
                event.deltaY < 0 &&
                event.currentTarget.scrollTop <= 100 &&
                !olderError
              )
                void loadOlder();
            }}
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
            {olderLoading || olderError ? (
              <div className="history-limit">
                {olderLoading ? (
                  <p role="status">Loading older messages…</p>
                ) : null}
                {olderError ? (
                  <>
                    <p role="alert">
                      Could not load older messages: {olderError}
                    </p>
                    <button onClick={loadOlder}>Retry older messages</button>
                  </>
                ) : null}
              </div>
            ) : null}
            {history &&
            !history.nextCursor &&
            !olderLoading &&
            !messages.length ? (
              <div className="empty-channel">
                <h2>
                  <Icon name="hash" />
                  {channel.name}
                </h2>
                <p>
                  This channel has no messages yet. Write the first message
                  below.
                </p>
              </div>
            ) : null}
            {history && messages.length ? (
              <ol className="message-list">
                {messages.map((message, index) => {
                  const author = users.find((u) => u.id === message.user);
                  const name =
                    author?.real_name || author?.name || "Unknown user";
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
                        aria-label={`Message from ${name}, ${timeFormat.format(date)}.`}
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
                        <ReactionChips {...reactionControls(message)} />
                        {message.reply_count ? (
                          <button
                            className="reply-count"
                            onClick={(event) =>
                              openThread(message.ts, event.currentTarget)
                            }
                          >
                            {message.reply_count}{" "}
                            {message.reply_count === 1 ? "reply" : "replies"}
                          </button>
                        ) : null}
                        <div
                          className="message-actions"
                          role="group"
                          aria-label="Message actions"
                        >
                          <ReactionPicker {...reactionControls(message)} />
                          <button
                            className="thread-action"
                            aria-label="Reply in thread"
                            onClick={(event) =>
                              openThread(message.ts, event.currentTarget)
                            }
                          >
                            <Icon name="chat" />
                          </button>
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
              <div
                className="formatting-tools"
                aria-label="Formatting unavailable"
              >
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
                        [
                          "B",
                          "I",
                          "U",
                          "S",
                          "¶",
                          "↗",
                          "☷",
                          "☰",
                          "❞",
                          "‹/›",
                          "▣",
                        ][i]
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
                  disabled={
                    !writable || !composer.draft.trim() || composer.pending
                  }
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
                  <strong>Enter</strong> to send ·{" "}
                  <strong>Shift + Enter</strong> for a new line · Plain text
                  only
                </>
              )}
            </p>
          </div>
        </div>
        {thread ? (
          <ThreadView
            key={thread}
            channel={channel.id}
            root={thread}
            users={users}
            reactionControls={reactionControls}
            reactionReadEpoch={reactionReadEpoch}
            onReactionRead={onReactionRead}
            writable={writable}
            composer={threadComposer(thread)}
            onDraft={(text) => onThreadDraft(thread, text)}
            onSend={() => onThreadSend(thread)}
            onClose={closeThread}
            onParent={onThreadParent}
          />
        ) : null}
      </div>
    </>
  );
}

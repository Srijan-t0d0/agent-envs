import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { loadReplies, type Message, type User } from "./api";
import { Icon, Unavailable } from "./icons";
import { MessageEditor, type MessageMutation } from "./MessageEditor";
import {
  ReactionChips,
  ReactionPicker,
  type ReactionControls,
} from "./Reactions";

type Composer = {
  draft: string;
  pending: boolean;
  error: string;
  confirmed: Message[];
};
type Props = {
  channel: string;
  root: string;
  users: User[];
  currentUserId: string;
  resolveMessage(message: Message): Message | null;
  messageMutation(ts: string): MessageMutation | undefined;
  onChangeMessage(message: Message, text?: string): Promise<boolean>;
  messageEpoch: number;
  reactionControls(message: Message): ReactionControls;
  reactionReadEpoch(): number;
  onReactionRead(messages: Message[], epoch: number): void;
  writable: boolean;
  composer: Composer;
  onDraft(text: string): void;
  onSend(): void;
  onClose(): void;
  onParent(message: Message): void;
};

export function ThreadView({
  channel,
  root,
  users,
  currentUserId,
  resolveMessage,
  messageMutation,
  onChangeMessage,
  messageEpoch,
  reactionControls,
  reactionReadEpoch,
  onReactionRead,
  writable,
  composer,
  onDraft,
  onSend,
  onClose,
  onParent,
}: Props) {
  const [messages, setMessages] = useState<Message[]>();
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const editor = useRef<HTMLTextAreaElement>(null);
  const parentCallback = useRef(onParent);
  parentCallback.current = onParent;
  const reactionRead = useRef({ reactionReadEpoch, onReactionRead });
  reactionRead.current = { reactionReadEpoch, onReactionRead };
  useEffect(() => {
    editor.current?.focus();
  }, []);
  useEffect(() => {
    const abort = new AbortController();
    let active = true;
    setError("");
    const reactionEpoch = reactionRead.current.reactionReadEpoch();
    async function read() {
      const seen = new Set<string>();
      const rows = new Map<string, Message>();
      let cursor = "";
      do {
        const page = await loadReplies(channel, root, cursor, abort.signal);
        for (const row of page.messages) rows.set(row.ts, row);
        cursor = page.nextCursor;
        if (cursor && seen.has(cursor))
          throw new Error("The server repeated a thread page.");
        if (cursor) seen.add(cursor);
      } while (cursor);
      const result = [...rows.values()];
      const parent = result.find((row) => row.ts === root);
      if (!parent || result.some((row) => row.thread_ts !== root))
        throw new Error("Invalid thread response.");
      result.sort((a, b) =>
        BigInt(a.ts.replace(".", "")) < BigInt(b.ts.replace(".", ""))
          ? -1
          : BigInt(a.ts.replace(".", "")) > BigInt(b.ts.replace(".", ""))
            ? 1
            : 0,
      );
      if (active) {
        reactionRead.current.onReactionRead(result, reactionEpoch);
        setMessages(result);
        parentCallback.current(parent);
      }
    }
    void read().catch((reason: unknown) => {
      if (active)
        setError(
          reason instanceof Error ? reason.message : "Thread unavailable.",
        );
    });
    return () => {
      active = false;
      abort.abort();
    };
  }, [channel, root, attempt, composer.confirmed.length, messageEpoch]);
  const byTimestamp = new Map(
    composer.confirmed.map((message) => [message.ts, message]),
  );
  for (const message of messages ?? []) byTimestamp.set(message.ts, message);
  const displayed = [...byTimestamp.values()]
    .map(resolveMessage)
    .filter((message): message is Message => message !== null)
    .sort((a, b) => {
      if (a.ts === root) return -1;
      if (b.ts === root) return 1;
      const aTime = BigInt(a.ts.replace(".", ""));
      const bTime = BigInt(b.ts.replace(".", ""));
      return aTime < bTime ? -1 : aTime > bTime ? 1 : 0;
    });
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
    <section
      className="thread-panel"
      aria-label="Thread"
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.stopPropagation();
          onClose();
        }
      }}
    >
      <header className="thread-header">
        <strong>Thread</strong>
        <button aria-label="Close thread" onClick={onClose}>
          ×
        </button>
      </header>
      <div className="thread-content">
        {!messages && !error ? <p role="status">Loading thread…</p> : null}
        {error ? (
          <div role="alert">
            Could not load thread: {error}{" "}
            <button onClick={() => setAttempt((n) => n + 1)}>
              Retry thread
            </button>
          </div>
        ) : null}
        {displayed.map((message, index) => {
          const user = message.deleted
            ? undefined
            : users.find((item) => item.id === message.user);
          const name = user?.real_name || user?.name || "Unknown user";
          return (
            <div key={message.ts}>
              {index === 1 && displayed[0].ts === root ? (
                <div className="thread-divider">
                  {displayed.length - 1}{" "}
                  {displayed.length === 2 ? "reply" : "replies"}
                </div>
              ) : null}
              {message.deleted ? (
                <article className="thread-message" data-thread-ts={message.ts}>
                  This message was deleted.
                </article>
              ) : (
                <article
                  className="thread-message"
                  data-thread-ts={message.ts}
                  tabIndex={0}
                >
                  <div className="thread-avatar" aria-hidden="true">
                    {name
                      .split(" ")
                      .map((part) => part[0])
                      .slice(0, 2)
                      .join("")}
                  </div>
                  <div>
                    <strong>{name}</strong>{" "}
                    <time>
                      {new Intl.DateTimeFormat("en-US", {
                        hour: "numeric",
                        minute: "2-digit",
                      }).format(
                        new Date(Number(message.ts.split(".")[0]) * 1000),
                      )}
                    </time>
                    <MessageEditor
                      message={message}
                      allowed={writable && message.user === currentUserId}
                      state={messageMutation(message.ts)}
                      onEdit={(text) => onChangeMessage(message, text)}
                      onDelete={() => onChangeMessage(message)}
                    />
                    <ReactionChips {...reactionControls(message)} />
                  </div>
                  <div
                    className="message-actions thread-message-actions"
                    role="group"
                    aria-label="Message actions"
                  >
                    <ReactionPicker {...reactionControls(message)} />
                  </div>
                </article>
              )}
            </div>
          );
        })}
        {composer.error ? (
          <p className="send-error" role="alert">
            {composer.error}
          </p>
        ) : null}
        <form
          className="composer thread-composer"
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
            ].map((label, i) => (
              <Unavailable key={label} name={label}>
                <span>{["B", "I", "U", "S", "¶", "↗", "☷", "☰"][i]}</span>
              </Unavailable>
            ))}
          </div>
          <textarea
            ref={editor}
            aria-label="Reply to thread"
            placeholder="Reply to thread…"
            value={composer.draft}
            onChange={(event) => onDraft(event.target.value)}
            onKeyDown={onKey}
            disabled={!writable || composer.pending}
            rows={1}
          />
          <label className="thread-broadcast">
            <input type="checkbox" disabled /> Also send to channel (not
            available)
          </label>
          <div className="composer-actions">
            <Unavailable name="Attach">
              <Icon name="plus" />
            </Unavailable>
            <span className="plain-text-badge">Aa</span>
            <Unavailable name="Emoji">
              <Icon name="emoji" />
            </Unavailable>
            <span className="composer-action-space" />
            <button
              className="send-button"
              type="submit"
              aria-label="Send reply"
              disabled={!writable || !composer.draft.trim() || composer.pending}
            >
              <Icon name="send" />
            </button>
          </div>
        </form>
      </div>
    </section>
  );
}

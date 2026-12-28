// Parity batch 3 (F1): Slack's "Threads" view. Lists the threads the user
// follows (newest reply first) with unread state, "Open in channel" links and
// an inline reply composer per thread.
import { useEffect, useState } from "react";
import {
  loadThreads,
  markThread,
  postThreadReply,
  type Channel,
  type FollowedThread,
  type Message,
  type User,
  type Workspace,
} from "./api";
import { formatClock, personName } from "./identity-display";
import { Icon } from "./icons";
import { RichEditor } from "./RichEditor";
import { RichMessage } from "./RichMessage";
import { hasRichContent, type RichBlocks } from "./rich-text";
import { broadcastLabel, threadConversationLabel } from "./ThreadView";
import "./threads.css";

type Props = {
  workspace: Workspace;
  onOpenThread(channel: Channel, thread: string, message?: string): void;
  onOpenChannel(channel: Channel): void;
};

export function ThreadsView({ workspace, onOpenThread, onOpenChannel }: Props) {
  const [threads, setThreads] = useState<FollowedThread[]>();
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  // Unread state as first shown: viewing the list marks the threads read.
  const [seenUnread, setSeenUnread] = useState<Record<string, number>>({});
  useEffect(() => {
    const abort = new AbortController();
    setError("");
    loadThreads(abort.signal)
      .then(({ threads: rows }) => {
        setThreads(rows);
        const unread = rows.filter((row) => row.unread_count);
        if (unread.length) {
          setSeenUnread((old) => ({
            ...old,
            ...Object.fromEntries(
              unread.map((row) => [key(row), row.unread_count]),
            ),
          }));
          for (const row of unread)
            void markThread(row.channel, row.thread_ts).catch(() => {});
        }
      })
      .catch((reason: unknown) => {
        if (!abort.signal.aborted)
          setError(
            reason instanceof Error ? reason.message : "Threads unavailable.",
          );
      });
    return () => abort.abort();
  }, [attempt]);
  return (
    <section className="threads-view" aria-label="Threads">
      <header>
        <h1>Threads</h1>
      </header>
      {!threads && !error ? (
        <p className="state-panel" role="status">
          Loading threads…
        </p>
      ) : null}
      {error ? (
        <div className="state-panel" role="alert">
          Could not load threads: {error}{" "}
          <button onClick={() => setAttempt((n) => n + 1)}>Retry</button>
        </div>
      ) : null}
      {threads && !threads.length ? (
        <div className="state-panel" role="status">
          <p>
            <strong>No threads yet.</strong> Threads you start, reply to or are
            mentioned in show up here.
          </p>
        </div>
      ) : null}
      {threads?.length ? (
        <ol className="threads-list" aria-label="Followed threads">
          {threads.map((thread) => {
            const channel = workspace.channels.find(
              (item) => item.id === thread.channel,
            );
            if (!channel) return null;
            return (
              <ThreadCard
                key={key(thread)}
                thread={thread}
                channel={channel}
                workspace={workspace}
                unread={seenUnread[key(thread)] ?? thread.unread_count}
                onOpenThread={onOpenThread}
                onOpenChannel={onOpenChannel}
                onReplied={() => setAttempt((n) => n + 1)}
              />
            );
          })}
        </ol>
      ) : null}
    </section>
  );
}

const key = (thread: FollowedThread) => `${thread.channel}:${thread.thread_ts}`;

function ThreadCard({
  thread,
  channel,
  workspace,
  unread,
  onOpenThread,
  onOpenChannel,
  onReplied,
}: {
  thread: FollowedThread;
  channel: Channel;
  workspace: Workspace;
  unread: number;
  onOpenThread(channel: Channel, thread: string, message?: string): void;
  onOpenChannel(channel: Channel): void;
  onReplied(): void;
}) {
  const users = workspace.users as User[];
  const label = threadConversationLabel(channel, users, workspace.userId);
  const [draft, setDraft] = useState("");
  const [blocks, setBlocks] = useState<RichBlocks | null>(null);
  const [broadcast, setBroadcast] = useState(false);
  const [pending, setPending] = useState(false);
  const [sendError, setSendError] = useState("");
  const [sent, setSent] = useState<Message[]>([]);
  const hidden = thread.reply_count - thread.replies.length;
  const writable = channel.is_member && !channel.is_archived;
  async function send() {
    if (pending || !hasRichContent(draft, blocks)) return;
    setPending(true);
    setSendError("");
    try {
      const posted = await postThreadReply(
        channel.id,
        thread.thread_ts,
        draft,
        blocks,
        broadcast,
      );
      setSent((old) => [...old, posted]);
      setDraft("");
      setBlocks(null);
      setBroadcast(false);
      onReplied();
    } catch (reason) {
      setSendError(
        reason instanceof Error ? reason.message : "Reply not sent.",
      );
    } finally {
      setPending(false);
    }
  }
  const shown = [
    ...thread.replies,
    ...sent.filter(
      (item) => !thread.replies.some((reply) => reply.ts === item.ts),
    ),
  ];
  return (
    <li
      className={`threads-card${unread ? " is-unread" : ""}`}
      aria-label={`Thread in ${label}${unread ? `, ${unread} unread ${unread === 1 ? "reply" : "replies"}` : ""}`}
    >
      <header>
        <strong>{label}</strong>
        {unread ? (
          <span className="threads-unread">
            {unread} new {unread === 1 ? "reply" : "replies"}
          </span>
        ) : null}
        <button type="button" onClick={() => onOpenChannel(channel)}>
          Open in channel
        </button>
        <button
          type="button"
          onClick={() => onOpenThread(channel, thread.thread_ts)}
        >
          View thread
        </button>
      </header>
      <ThreadLine message={thread.root} users={users} workspace={workspace} />
      {hidden > 0 ? (
        <button
          type="button"
          className="threads-more"
          onClick={() => onOpenThread(channel, thread.thread_ts)}
        >
          Show {hidden} more {hidden === 1 ? "reply" : "replies"}
        </button>
      ) : null}
      {shown.map((reply) => (
        <ThreadLine
          key={reply.ts}
          message={reply}
          users={users}
          workspace={workspace}
        />
      ))}
      {sendError ? (
        <p className="send-error" role="alert">
          Reply not sent: {sendError}
        </p>
      ) : null}
      {writable ? (
        <form
          className="composer thread-composer"
          onSubmit={(event) => {
            event.preventDefault();
            void send();
          }}
        >
          <RichEditor
            currentUserId={workspace.userId}
            label={`Reply to thread in ${label}`}
            placeholder="Reply…"
            text={draft}
            blocks={blocks}
            users={users}
            channels={workspace.channels}
            conversation={channel}
            onChange={(text, value) => {
              setDraft(text);
              setBlocks(value);
            }}
            onSend={() => void send()}
            disabled={pending}
            actions={
              <button
                className="send-button"
                type="submit"
                aria-label="Send now"
                disabled={pending || !hasRichContent(draft, blocks)}
              >
                <Icon name="send" />
              </button>
            }
          >
            <label className="thread-broadcast">
              <input
                type="checkbox"
                checked={broadcast}
                disabled={pending}
                onChange={(event) => setBroadcast(event.target.checked)}
              />{" "}
              {broadcastLabel(channel, label)}
            </label>
          </RichEditor>
        </form>
      ) : null}
    </li>
  );
}

function ThreadLine({
  message,
  users,
  workspace,
}: {
  message: Message;
  users: User[];
  workspace: Workspace;
}) {
  if (message.deleted)
    return <div className="threads-message">This message was deleted.</div>;
  const author = users.find((user) => user.id === message.user);
  const name = personName(author) || "Unknown user";
  return (
    <div className="threads-message" data-thread-ts={message.ts}>
      <div className="thread-avatar" aria-hidden="true">
        {name
          .split(" ")
          .map((part) => part[0])
          .slice(0, 2)
          .join("")}
      </div>
      <div>
        <strong>{name}</strong>
        <time>
          {formatClock(new Date(Number(message.ts.split(".")[0]) * 1000))}
        </time>
        <div>
          <RichMessage
            text={message.text}
            blocks={message.blocks}
            users={users}
            channels={workspace.channels}
            currentUserId={workspace.userId}
          />
        </div>
      </div>
    </div>
  );
}

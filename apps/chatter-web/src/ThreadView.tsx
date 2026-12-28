import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { formatClock, personName, statusOf } from "./identity-display";
import {
  getPermalink,
  loadReplies,
  markThreadUnread,
  setReplyBroadcast,
  setReplyChannelCopy,
  setThreadFollowing,
  type LiveMessage,
  type Message,
  type User,
  type Channel,
} from "./api";
import { RichMessage } from "./RichMessage";
import "./threads.css";
import { RichEditor } from "./RichEditor";
import { hasRichContent, type RichBlocks } from "./rich-text";
import { Icon } from "./icons";
import { MessageEditor, type MessageMutation } from "./MessageEditor";
import { canForwardMessage } from "./Forwarding";
import { AttachButton, PendingChips, type PendingFile } from "./Attachments";
import {
  ReactionChips,
  ReactionPicker,
  type ReactionControls,
} from "./Reactions";

type Composer = {
  draft: string;
  blocks: RichBlocks | null;
  pending: boolean;
  error: string;
  confirmed: Message[];
  draftStatus?: ReactNode;
  sendDisabled?: boolean;
  files?: PendingFile[];
  onAttach?(files: File[]): void;
  onRemoveFile?(localId: string): void;
};
type Props = {
  channel: string;
  root: string;
  users: User[];
  channels: Channel[];
  onUser(id: string): void;
  onChannel(id: string, ts?: string): void;
  onForwardSource(
    snapshot: import("./api").MessageTarget,
    opener: HTMLButtonElement,
  ): void;
  onForward?(
    message: LiveMessage,
    opener: HTMLButtonElement | null,
    rootHasLiveReplies?: boolean,
  ): void;
  messageTarget: string | null;
  navigationEpoch: number;
  onMessageUnavailable(): void;
  currentUserId: string;
  resolveMessage(message: Message): Message | null;
  messageMutation(ts: string): MessageMutation | undefined;
  onChangeMessage(
    message: Message,
    text?: string,
    blocks?: RichBlocks | null,
    removeForward?: boolean,
  ): Promise<boolean>;
  messageEpoch: number;
  reactionControls(message: Message): ReactionControls;
  reactionReadEpoch(): number;
  onReactionRead(messages: Message[], epoch: number): void;
  writable: boolean;
  /** Why replies are off, shown in place of the reply box's hint. */
  lockedReason?: string;
  composer: Composer;
  onDraft(text: string, blocks: RichBlocks | null): void;
  onSend(): void;
  scheduleAction?: ReactNode;
  onClose(): void;
  onParent(message: Message): void;
  /** B6 (TH1): a reply's channel copy was added or removed. */
  onBroadcastChange?(message: LiveMessage): void;
};

/** Briefly mark the navigated-to message (search results, links, Activity). */
function highlightTarget(element: HTMLElement) {
  element.classList.add("is-search-highlight");
  element.setAttribute("data-highlighted", "true");
  setTimeout(() => {
    element.classList.remove("is-search-highlight");
    element.removeAttribute("data-highlighted");
  }, 6000);
}

export function ThreadView({
  channel,
  root,
  users,
  channels,
  onUser,
  onChannel,
  currentUserId,
  resolveMessage,
  messageMutation,
  onChangeMessage,
  onForward,
  messageTarget,
  navigationEpoch,
  onMessageUnavailable,
  onForwardSource,
  messageEpoch,
  reactionControls,
  reactionReadEpoch,
  onReactionRead,
  writable,
  lockedReason,
  composer,
  onDraft,
  onSend,
  scheduleAction,
  onClose,
  onParent,
  onBroadcastChange,
}: Props) {
  const sourceChannel = channels.find((item) => item.id === channel);
  const [messages, setMessages] = useState<Message[]>();
  // Parity batch 3: follow state (D7/F4), "Also send to #channel" (F5).
  const [followOverride, setFollowOverride] = useState<boolean>();
  const [broadcast, setBroadcast] = useState(false);
  const [notice, setNotice] = useState("");
  const [headerMenu, setHeaderMenu] = useState(false);
  const headerMenuButton = useRef<HTMLButtonElement>(null);
  const conversationLabel = threadConversationLabel(
    sourceChannel,
    users,
    currentUserId,
  );
  useEffect(() => {
    setBroadcast(false);
    setReplyBroadcast(channel, root, false);
  }, [channel, root, composer.confirmed.length]);
  useEffect(
    () => () => setReplyBroadcast(channel, root, false),
    [channel, root],
  );
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(""), 4000);
    return () => clearTimeout(timer);
  }, [notice]);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const content = useRef<HTMLDivElement>(null);
  const [loadedNavigation, setLoadedNavigation] = useState<{
    epoch: number;
    target: string | null;
  }>();
  const scrolledNavigation = useRef("");
  const parentCallback = useRef(onParent);
  parentCallback.current = onParent;
  const reactionRead = useRef({ reactionReadEpoch, onReactionRead });
  reactionRead.current = { reactionReadEpoch, onReactionRead };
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
      const targetMissing =
        messageTarget &&
        !result.some((row) => row.ts === messageTarget && !row.deleted) &&
        !(
          messageTarget === root &&
          parent.deleted &&
          result.some((row) => row.ts !== root && !row.deleted)
        );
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
        setFollowOverride(undefined);
        parentCallback.current(parent);
        if (targetMissing) onMessageUnavailable();
        else
          setLoadedNavigation({
            epoch: navigationEpoch,
            target: messageTarget,
          });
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
  }, [
    channel,
    root,
    attempt,
    composer.confirmed.length,
    messageEpoch,
    navigationEpoch,
    messageTarget,
  ]);
  useLayoutEffect(() => {
    const intent = JSON.stringify([navigationEpoch, messageTarget]);
    if (
      !messageTarget ||
      loadedNavigation?.epoch !== navigationEpoch ||
      loadedNavigation.target !== messageTarget ||
      scrolledNavigation.current === intent
    )
      return;
    const element = [
      ...(content.current?.querySelectorAll<HTMLElement>("[data-thread-ts]") ??
        []),
    ].find((item) => item.dataset.threadTs === messageTarget);
    if (element) {
      scrolledNavigation.current = intent;
      element.scrollIntoView({ block: "center" });
      highlightTarget(element);
    }
  }, [messageTarget, navigationEpoch, loadedNavigation, messages]);
  const byTimestamp = new Map(
    composer.confirmed.map((message) => [message.ts, message]),
  );
  for (const message of messages ?? []) byTimestamp.set(message.ts, message);
  const rootMessage = messages?.find((item) => item.ts === root);
  const following =
    followOverride ??
    (rootMessage && !rootMessage.deleted
      ? Boolean(rootMessage.subscribed)
      : false);
  const toggleFollowing = () => {
    const next = !following;
    setFollowOverride(next);
    void setThreadFollowing(channel, root, next)
      .then((value) => {
        setFollowOverride(value);
        setNotice(
          value
            ? "You’ll be notified about new replies."
            : "You won’t be notified about new replies.",
        );
      })
      .catch(() => {
        setFollowOverride(!next);
        setNotice("Couldn’t update notifications for this thread.");
      });
  };
  const replyNotifications = { following, toggle: toggleFollowing };
  // B6 (TH1): "Send reply to this channel" / "Remove reply from channel…".
  const [removing, setRemoving] = useState<LiveMessage | null>(null);
  const changeChannelCopy = (message: LiveMessage, on: boolean) =>
    setReplyChannelCopy(channel, message.ts, on).then(
      (updated) => {
        setMessages((old) =>
          old?.map((item) => (item.ts === updated.ts ? updated : item)),
        );
        onBroadcastChange?.(updated);
        setNotice(
          on
            ? "Reply also sent to the channel."
            : "Reply removed from the channel.",
        );
      },
      () =>
        setNotice(
          on
            ? "Couldn’t send the reply to the channel."
            : "Couldn’t remove the reply from the channel.",
        ),
    );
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
        <div className="thread-title">
          <strong>Thread</strong>
          {conversationLabel ? (
            <button
              type="button"
              className="thread-conversation"
              onClick={() => onChannel(channel)}
            >
              {conversationLabel}
            </button>
          ) : null}
        </div>
        <div className="thread-header-actions">
          <button
            ref={headerMenuButton}
            type="button"
            className="thread-kebab"
            aria-label="More actions for this thread"
            title="More actions"
            aria-haspopup="menu"
            aria-expanded={headerMenu}
            onClick={() => setHeaderMenu((open) => !open)}
          >
            <Icon name="more" />
          </button>
          {headerMenu ? (
            <ThreadHeaderMenu
              following={following}
              onClose={() => {
                setHeaderMenu(false);
                headerMenuButton.current?.focus();
              }}
              onToggleFollowing={toggleFollowing}
              onCopyLink={() =>
                void getPermalink(channel, root)
                  .then((link) => navigator.clipboard.writeText(link))
                  .then(() => setNotice("Link copied to clipboard."))
                  .catch(() => setNotice("Couldn’t copy the link."))
              }
            />
          ) : null}
          <button
            aria-label="Close thread"
            className="thread-close"
            onClick={onClose}
          >
            ×
          </button>
        </div>
      </header>
      {notice ? (
        <p className="thread-notice" role="status">
          {notice}
        </p>
      ) : null}
      <div className="thread-content" ref={content}>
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
          const name = personName(user) || "Unknown user";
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
                  aria-label={`Message from ${name}, ${formatClock(new Date(Number(message.ts.split(".")[0]) * 1000))}.`}
                >
                  <button
                    type="button"
                    className="thread-avatar author-avatar"
                    aria-hidden="true"
                    tabIndex={-1}
                    onClick={(event) => {
                      event.currentTarget.focus();
                      if (message.user) onUser(message.user);
                    }}
                  >
                    {name
                      .split(" ")
                      .map((part) => part[0])
                      .slice(0, 2)
                      .join("")}
                  </button>
                  <div>
                    <strong>
                      <button
                        type="button"
                        className="author-name"
                        onClick={(event) => {
                          event.currentTarget.focus();
                          if (message.user) onUser(message.user);
                        }}
                      >
                        {name}
                      </button>
                    </strong>
                    {statusOf(user) ? (
                      <span
                        className="status-emoji"
                        title={statusOf(user)!.text}
                      >
                        {statusOf(user)!.emoji}
                      </span>
                    ) : null}{" "}
                    <time>
                      {formatClock(
                        new Date(Number(message.ts.split(".")[0]) * 1000),
                      )}
                    </time>
                    <MessageEditor
                      currentUserId={currentUserId}
                      message={message}
                      allowed={writable && message.user === currentUserId}
                      state={messageMutation(message.ts)}
                      onEdit={(text, blocks, removeForward) =>
                        onChangeMessage(message, text, blocks, removeForward)
                      }
                      onForward={
                        onForward && canForwardMessage(sourceChannel, message)
                          ? (opener) =>
                              onForward(
                                message,
                                opener,
                                displayed.some(
                                  (item) => item.ts !== root && !item.deleted,
                                ),
                              )
                          : undefined
                      }
                      onForwardSource={onForwardSource}
                      onDelete={() => onChangeMessage(message)}
                      users={users}
                      channels={channels}
                      onUser={onUser}
                      onChannel={onChannel}
                      channelId={channel}
                      canPin={writable}
                      hoverActions={
                        <ReactionPicker {...reactionControls(message)} />
                      }
                      replyNotifications={replyNotifications}
                      extraItems={
                        writable &&
                        message.ts !== root &&
                        message.user === currentUserId
                          ? [
                              message.broadcast
                                ? {
                                    key: "unbroadcast",
                                    label: "Remove reply from channel…",
                                    run: () => setRemoving(message),
                                  }
                                : {
                                    key: "broadcast",
                                    label: "Send reply to this channel",
                                    run: () =>
                                      void changeChannelCopy(message, true),
                                  },
                            ]
                          : undefined
                      }
                      onMarkUnread={() =>
                        void markThreadUnread(channel, root, message.ts)
                          .then(() =>
                            setNotice(
                              "Marked unread. New replies from here on show in Threads.",
                            ),
                          )
                          .catch(() =>
                            setNotice("Couldn’t mark this message unread."),
                          )
                      }
                    />
                    {message.broadcast && message.ts !== root ? (
                      <button
                        type="button"
                        className="thread-broadcast-label"
                        onClick={() => onChannel(channel, message.ts)}
                      >
                        Also sent to the channel
                      </button>
                    ) : null}
                    <ReactionChips {...reactionControls(message)} />
                  </div>
                </article>
              )}
            </div>
          );
        })}
        {composer.draftStatus}
        {!writable && lockedReason ? (
          <p className="thread-locked" role="note">
            {lockedReason}
          </p>
        ) : null}
        {composer.error ? (
          <p className="send-error" role="alert">
            {composer.error}
          </p>
        ) : null}
        <form
          className="composer thread-composer"
          onSubmit={(event) => {
            event.preventDefault();
            if (writable && !composer.pending && !composer.sendDisabled)
              onSend();
          }}
        >
          <RichEditor
            autoFocus
            currentUserId={currentUserId}
            label="Reply to thread"
            placeholder={!writable && lockedReason ? lockedReason : "Reply…"}
            conversation={sourceChannel}
            text={composer.draft}
            blocks={composer.blocks}
            users={users}
            channels={channels}
            onChange={onDraft}
            onSend={() => {
              if (!composer.sendDisabled) onSend();
            }}
            disabled={!writable || composer.pending}
            onEditLast={() =>
              editLastReply(content.current, currentUserId, displayed, root)
            }
            attach={
              composer.onAttach ? (
                <AttachButton
                  disabled={!writable || composer.pending}
                  onFiles={composer.onAttach}
                  channels={channels}
                  channelId={channel}
                  threadTs={root}
                  currentUserId={currentUserId}
                />
              ) : undefined
            }
            actions={
              <>
                <button
                  className="send-button"
                  type="submit"
                  aria-label="Send now"
                  disabled={
                    !writable ||
                    (!hasRichContent(composer.draft, composer.blocks) &&
                      !composer.files?.some((f) => f.status === "ready")) ||
                    Boolean(
                      composer.files?.some((f) => f.status === "uploading"),
                    ) ||
                    composer.pending ||
                    composer.sendDisabled
                  }
                >
                  <Icon name="send" />
                </button>
                {scheduleAction}
              </>
            }
          >
            <PendingChips
              items={composer.files ?? []}
              onRemove={(id) => composer.onRemoveFile?.(id)}
            />
            <label className="thread-broadcast">
              <input
                type="checkbox"
                checked={broadcast}
                disabled={!writable || composer.pending}
                onChange={(event) => {
                  setBroadcast(event.target.checked);
                  setReplyBroadcast(channel, root, event.target.checked);
                }}
              />{" "}
              {broadcastLabel(sourceChannel, conversationLabel)}
            </label>
          </RichEditor>
        </form>
      </div>
      {removing ? (
        <RemoveFromChannelDialog
          message={removing}
          users={users}
          channels={channels}
          currentUserId={currentUserId}
          onCancel={() => setRemoving(null)}
          onRemove={() => {
            const target = removing;
            setRemoving(null);
            void changeChannelCopy(target, false);
          }}
        />
      ) : null}
    </section>
  );
}

/**
 * B6 (CO1): ↑ in an empty composer edits your last message, via the
 * message row's own "E" shortcut. Returns false when there is none.
 */
export function editLastMessage(
  list: HTMLElement | null,
  selector: string,
  ts: string | undefined,
) {
  if (!list || !ts) return false;
  const row = [...list.querySelectorAll<HTMLElement>(selector)].find(
    (item) => (item.dataset.messageTs ?? item.dataset.threadTs) === ts,
  );
  if (!row) return false;
  row.scrollIntoView({ block: "nearest" });
  row.dispatchEvent(
    new KeyboardEvent("keydown", { key: "e", bubbles: true, cancelable: true }),
  );
  return true;
}
function editLastReply(
  list: HTMLElement | null,
  currentUserId: string,
  messages: Message[],
  root: string,
) {
  const own = [...messages]
    .reverse()
    .find(
      (item) =>
        !item.deleted &&
        item.user === currentUserId &&
        !item.subtype &&
        (item.ts !== root || messages.length === 1),
    );
  return editLastMessage(list, "[data-thread-ts]", own?.ts);
}

/** B6 (TH1): Slack's "Remove from channel" confirmation for a reply's channel copy. */
export function RemoveFromChannelDialog({
  message,
  users,
  channels,
  currentUserId,
  onCancel,
  onRemove,
}: {
  message: LiveMessage;
  users: User[];
  channels: Channel[];
  currentUserId: string;
  onCancel(): void;
  onRemove(): void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  const author =
    personName(users.find((user) => user.id === message.user)) ||
    "Unknown user";
  return (
    <dialog
      ref={dialog}
      className="snippet-dialog remove-from-channel"
      aria-label="Remove from channel"
      onCancel={(event) => {
        event.preventDefault();
        event.stopPropagation();
        onCancel();
      }}
      onKeyDown={(event) => {
        if (event.key === "Escape") event.stopPropagation();
      }}
    >
      <div className="snippet-dialog-form">
        <h2>Remove from channel</h2>
        <p>
          Are you sure you want to remove this message from the channel? The
          original reply will still be visible in its thread.
        </p>
        <blockquote className="remove-from-channel-preview">
          <strong>{author}</strong>
          <RichMessage
            text={message.text}
            blocks={message.blocks}
            users={users}
            channels={channels}
            currentUserId={currentUserId}
          />
        </blockquote>
        <div className="snippet-dialog-actions">
          <button type="button" onClick={onCancel}>
            Cancel
          </button>
          <button type="button" className="danger" autoFocus onClick={onRemove}>
            Remove Message
          </button>
        </div>
      </div>
    </dialog>
  );
}

/** "# general", a DM partner's name, or a group DM's member names. */
export function threadConversationLabel(
  channel: Channel | undefined,
  users: User[],
  currentUserId: string,
) {
  if (!channel) return "";
  if (channel.is_im) {
    const other =
      channel.members?.find((id) => id !== currentUserId) ?? currentUserId;
    return personName(users.find((user) => user.id === other)) || channel.name;
  }
  if (channel.is_mpim) return channel.group_display_name || channel.name;
  return `# ${channel.name}`;
}

/** Slack: "Also send to #channel" in channels, "Also send as direct message" in DMs. */
export function broadcastLabel(channel: Channel | undefined, label: string) {
  if (channel?.is_im || channel?.is_mpim) return "Also send as direct message";
  return `Also send to ${label.replace("# ", "#")}`;
}

function ThreadHeaderMenu({
  following,
  onClose,
  onToggleFollowing,
  onCopyLink,
}: {
  following: boolean;
  onClose(): void;
  onToggleFollowing(): void;
  onCopyLink(): void;
}) {
  const menu = useRef<HTMLDivElement>(null);
  useEffect(() => {
    menu.current
      ?.querySelector<HTMLButtonElement>("[role=menuitem]:not(:disabled)")
      ?.focus();
    const outside = (event: MouseEvent) => {
      const target = event.target as Node;
      if (
        !menu.current?.contains(target) &&
        !(target instanceof Element && target.closest(".thread-kebab"))
      )
        onClose();
    };
    document.addEventListener("mousedown", outside);
    return () => document.removeEventListener("mousedown", outside);
  }, []);
  const run = (action: () => void) => () => {
    action();
    onClose();
  };
  return (
    <div
      ref={menu}
      className="thread-header-menu"
      role="menu"
      aria-label="Thread actions"
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.stopPropagation();
          onClose();
          return;
        }
        if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
        event.preventDefault();
        const items = [
          ...(menu.current?.querySelectorAll<HTMLButtonElement>(
            "[role=menuitem]:not(:disabled)",
          ) ?? []),
        ];
        const index = items.indexOf(
          document.activeElement as HTMLButtonElement,
        );
        items[
          (index + (event.key === "ArrowDown" ? 1 : -1) + items.length) %
            items.length
        ]?.focus();
      }}
    >
      <button type="button" role="menuitem" onClick={run(onToggleFollowing)}>
        {following
          ? "Turn off notifications for replies"
          : "Get notified about new replies"}
      </button>
      <button type="button" role="menuitem" onClick={run(onCopyLink)}>
        Copy link
      </button>
      <hr />
      <button
        type="button"
        role="menuitem"
        disabled
        title="Split view is not available in Chatter"
      >
        Open in split view
      </button>
    </div>
  );
}

import { ChannelHeader } from "./ChannelHeader";
import {
  formatClock,
  formatDateTime,
  personName,
  preferences,
  statusOf,
} from "./identity-display";
import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  loadHistory,
  loadProfile,
  type Channel,
  type Message,
  type User,
} from "./api";
import { Profile, type ExistingDm } from "./Profile";
import {
  ReactionChips,
  ReactionPicker,
  type ReactionControls,
} from "./Reactions";
import { Icon, Unavailable } from "./icons";
import {
  RemoveFromChannelDialog,
  ThreadView,
  editLastMessage,
} from "./ThreadView";
import {
  setReplyChannelCopy,
  setThreadFollowing,
  type LiveMessage,
} from "./api";
import { canForwardMessage } from "./Forwarding";
import { MessageEditor, type MessageMutation } from "./MessageEditor";
import { RichEditor } from "./RichEditor";
import { AttachButton, PendingChips, type PendingFile } from "./Attachments";
import { hasRichContent, type RichBlocks } from "./rich-text";

type Props = {
  /** Batch 7: the self-DM intro's "Edit Profile" opens the profile editor. */
  onEditProfile?(): void;
  initialThread?: string;
  messageTarget: string | null;
  onMessageUnavailable(): void;
  embedded?: boolean;
  prospective?: boolean;
  /** Opened from Drafts: focus the composer with the caret at the end. */
  focusComposer?: boolean;
  channel: Channel;
  users: User[];
  channels: Channel[];
  currentUserId: string;
  worldTime: number;
  resolveMessage(message: Message): Message | null;
  messageMutation(ts: string): MessageMutation | undefined;
  onChangeMessage(
    message: Message,
    text?: string,
    blocks?: RichBlocks | null,
    removeForward?: boolean,
  ): Promise<boolean>;
  onForward(
    message: import("./api").LiveMessage,
    opener: HTMLButtonElement | null,
    rootHasLiveReplies?: boolean,
  ): void;
  onForwardSource(
    snapshot: import("./api").MessageTarget,
    opener: HTMLButtonElement,
  ): void;
  onThreadContextChange(root?: string): void;
  navigationEpoch: number;
  messageNavigationPending: boolean;
  forwardRows: Message[];
  onForwardRowsApplied(rows: Message[]): void;
  onMessageChannel(id: string, ts?: string): void;
  /** V6: jump to a message (optionally in its thread) in this channel. */
  onOpenMessage?(thread: string | undefined, ts: string): void;
  messageEpoch: number;
  metadataEpoch: number;
  onMessagePerson(id: string): void;
  existingDm: ExistingDm;
  onDetails(members: boolean): void;
  /** Batch 4: open Details on a given tab, run header channel actions. */
  onDetailsTab?(tab: import("./ChannelHeader").DetailsTab): void;
  onManage?(method: string, args: Record<string, unknown>): Promise<boolean>;
  notificationDefault?: import("./api").ChannelNotificationLevel;
  reactionControls(message: Message): ReactionControls;
  reactionReadEpoch(): number;
  onReactionRead(messages: Message[], epoch: number): void;
  composer: {
    draft: string;
    blocks: RichBlocks | null;
    pending: boolean;
    error: string;
    confirmed: Message[];
    draftStatus?: ReactNode;
    messageLink?: import("./api").MessageLink | null;
    onRemoveLinkPreview?(): void;
    sendDisabled?: boolean;
    files?: PendingFile[];
    onAttach?(files: File[]): void;
    onRemoveFile?(localId: string): void;
  };
  onDraft(text: string, blocks: RichBlocks | null): void;
  onSend(): void;
  scheduleAction?: ReactNode;
  editActions?: ReactNode;
  threadScheduleAction?(ts: string): ReactNode;
  threadParent(ts: string): Message | undefined;
  onThreadParent(parent: Message): void;
  threadComposer(ts: string): Props["composer"];
  onThreadDraft(ts: string, text: string, blocks: RichBlocks | null): void;
  onThreadSend(ts: string): void;
  /** Read boundary captured when the conversation was opened; null hides the divider. */
  unreadBoundary?: string | null;
  onMarkUnread?(message: Message): void;
  onMarkRead?(): void;
};
const dayFormat = {
  format: (date: Date) =>
    formatDateTime(date, { month: "long", day: "numeric", year: "numeric" }),
};
function dateOf(ts: string): Date {
  return new Date(Number(ts.split(".")[0]) * 1000);
}
// B3 TH6: "Last reply today at 3:45 PM" (yesterday / on <date> otherwise).
function lastReplyLabel(ts: string, worldTime: number): string {
  const date = dateOf(ts);
  const day = dayFormat.format(date);
  const today = new Date(worldTime * 1000);
  const relative =
    day === dayFormat.format(today)
      ? "today"
      : day === dayFormat.format(new Date(today.getTime() - 86_400_000))
        ? "yesterday"
        : `on ${formatDateTime(date, { month: "long", day: "numeric" })}`;
  return `Last reply ${relative} at ${formatClock(date)}`;
}
// B3 MS2: ↑/↓ move focus between messages; ⇧⌘\ reacts to the last message.
function messageRows(list: Element): HTMLElement[] {
  return [
    ...list.querySelectorAll<HTMLElement>("article[data-message-ts][tabindex]"),
  ];
}
function moveMessageFocus(
  event: import("react").KeyboardEvent<HTMLOListElement>,
) {
  const row = event.target as HTMLElement;
  if (
    (event.key !== "ArrowUp" && event.key !== "ArrowDown") ||
    event.altKey ||
    event.metaKey ||
    event.ctrlKey ||
    event.shiftKey ||
    !row.matches("article[data-message-ts]")
  )
    return;
  const rows = messageRows(event.currentTarget);
  const next = rows[rows.indexOf(row) + (event.key === "ArrowUp" ? -1 : 1)];
  if (!next) return;
  event.preventDefault();
  next.focus();
  next.scrollIntoView({ block: "nearest" });
}
function microseconds(ts: string): bigint {
  return BigInt(ts.replace(".", ""));
}

/** Briefly mark the navigated-to message (search results, links, Activity). */
function highlightTarget(element: HTMLElement) {
  element.classList.add("is-search-highlight");
  element.setAttribute("data-highlighted", "true");
  setTimeout(() => {
    element.classList.remove("is-search-highlight");
    element.removeAttribute("data-highlighted");
  }, 6000);
}

export function ChannelView({
  onEditProfile,
  initialThread,
  messageTarget,
  onMessageUnavailable,
  embedded = false,
  prospective = false,
  focusComposer = false,
  channel,
  users,
  channels,
  currentUserId,
  worldTime,
  resolveMessage,
  messageMutation,
  onChangeMessage,
  onForward,
  onForwardSource,
  onThreadContextChange,
  navigationEpoch,
  messageNavigationPending,
  forwardRows,
  onForwardRowsApplied,
  onMessageChannel,
  onOpenMessage,
  messageEpoch,
  metadataEpoch,
  onMessagePerson,
  existingDm,
  onDetails,
  onDetailsTab,
  onManage,
  notificationDefault,
  reactionControls,
  reactionReadEpoch,
  onReactionRead,
  composer,
  onDraft,
  onSend,
  scheduleAction,
  editActions,
  threadScheduleAction,
  threadParent,
  onThreadParent,
  threadComposer,
  onThreadDraft,
  onThreadSend,
  unreadBoundary = null,
  onMarkUnread,
  onMarkRead,
}: Props) {
  const reactionRead = useRef({ reactionReadEpoch, onReactionRead });
  reactionRead.current = { reactionReadEpoch, onReactionRead };
  const [profileId, setProfileId] = useState<string>();
  const [profile, setProfile] = useState<User>();
  const [profileError, setProfileError] = useState("");
  const profileOpener = useRef<HTMLButtonElement>(null);
  // Parity batch 3 (D7): "Turn off notifications for replies" on thread roots.
  const [followOverrides, setFollowOverrides] = useState<
    Record<string, boolean>
  >({});
  useEffect(() => {
    if (!profileId) return;
    const abort = new AbortController();
    setProfile(undefined);
    setProfileError("");
    loadProfile(profileId, abort.signal)
      .then(setProfile)
      .catch((reason: unknown) => {
        if (!abort.signal.aborted)
          setProfileError(
            reason instanceof Error ? reason.message : "Profile unavailable.",
          );
      });
    return () => abort.abort();
  }, [profileId]);
  const seek = useRef<{
    target: string;
    done: boolean;
    phase: "waiting" | "loading" | "ready";
  } | null>(null);
  const skipSeekScroll = useRef(false);
  const [thread, setThread] = useState<string | undefined>(
    messageNavigationPending ? undefined : initialThread,
  );
  const threadNavigationEpoch = useRef(navigationEpoch);
  const threadIntent = useRef({ epoch: navigationEpoch, enabled: true });
  if (!messageNavigationPending) {
    threadNavigationEpoch.current = navigationEpoch;
    if (threadIntent.current.epoch !== navigationEpoch)
      threadIntent.current = { epoch: navigationEpoch, enabled: true };
  }
  useEffect(() => {
    if (!messageNavigationPending) setThread(initialThread);
  }, [initialThread, navigationEpoch, messageNavigationPending]);
  const threadOpener = useRef<HTMLElement>(null);
  function openThread(ts: string, opener: HTMLElement) {
    seek.current = null;
    threadIntent.current.enabled = false;
    onThreadContextChange(ts);
    threadOpener.current = opener;
    setThread(ts);
  }
  function closeThread() {
    seek.current = null;
    threadIntent.current.enabled = false;
    onThreadContextChange();
    setThread(undefined);
    threadOpener.current?.focus({ preventScroll: true });
  }
  const [history, setHistory] = useState<{
    messages: Message[];
    hasMore: boolean;
    nextCursor: string;
  }>();
  const [readyScope, setReadyScope] = useState<string>();
  const [olderLoading, setOlderLoading] = useState(false);
  const [olderError, setOlderError] = useState("");
  const controller = useRef<AbortController>(null);
  const seenCursors = useRef(new Set<string>());
  const anchor = useRef<{ ts: string; top: number } | null>(null);
  const loadingOlder = useRef(false);
  const previousScroll = useRef(0);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const historyScope = JSON.stringify([
    channel.id,
    channel.is_member,
    prospective,
    embedded,
    attempt,
  ]);
  const timeline = useRef<HTMLElement>(null);
  const editor = useRef<HTMLDivElement>(null);
  // B6 (TH1): a reply's channel copy, added from the thread or removed here.
  const [removingCopy, setRemovingCopy] = useState<LiveMessage | null>(null);
  const [copyEpoch, setCopyEpoch] = useState(0);
  const applyChannelCopy = (updated: LiveMessage, reloadThread = false) => {
    if (reloadThread) setCopyEpoch((n) => n + 1);
    setHistory(
      (current) =>
        current && {
          ...current,
          messages: updated.broadcast
            ? [
                ...current.messages.filter((item) => item.ts !== updated.ts),
                updated,
              ]
            : current.messages.filter((item) => item.ts !== updated.ts),
        },
    );
  };
  // B3 MS2: ⇧⌘\ opens the reaction picker on the latest message.
  useEffect(() => {
    if (embedded) return;
    const onKey = (event: KeyboardEvent) => {
      if (
        !(event.metaKey || event.ctrlKey) ||
        !event.shiftKey ||
        event.altKey ||
        (event.key !== "\\" && event.code !== "Backslash")
      )
        return;
      const rows = timeline.current ? messageRows(timeline.current) : [];
      const button = rows
        .at(-1)
        ?.querySelector<HTMLButtonElement>(
          'button[aria-label^="Add reaction"]:not(:disabled)',
        );
      if (!button) return;
      event.preventDefault();
      button.click();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [embedded]);
  useEffect(() => {
    let active = true;
    const abort = new AbortController();
    controller.current = abort;
    if (seek.current && !seek.current.done) seek.current.phase = "waiting";
    loadingOlder.current = false;
    setOlderLoading(false);
    setOlderError("");
    anchor.current = null;
    seenCursors.current = new Set();
    setReadyScope(undefined);
    setHistory(undefined);
    setError("");
    if (embedded && !channel.is_member) {
      setError(
        "This channel is unavailable until you join it from the channel directory.",
      );
      setReadyScope(historyScope);
      return () => {
        active = false;
        abort.abort();
      };
    }
    if (prospective) {
      setHistory({ messages: [], hasMore: false, nextCursor: "" });
      setReadyScope(historyScope);
      return () => {
        active = false;
        abort.abort();
      };
    }
    const reactionEpoch = reactionRead.current.reactionReadEpoch();
    loadHistory(channel.id, "", abort.signal)
      .then((result) => {
        if (active) {
          if (result.nextCursor) seenCursors.current.add(result.nextCursor);
          reactionRead.current.onReactionRead(result.messages, reactionEpoch);
          setHistory(result);
          setReadyScope(historyScope);
        }
      })
      .catch((reason: unknown) => {
        if (active)
          setError(
            reason instanceof Error ? reason.message : "History unavailable.",
          );
        if (active) setReadyScope(historyScope);
      });
    // A late response must not update a different channel or an unmounted view.
    return () => {
      active = false;
      abort.abort();
    };
  }, [channel.id, channel.is_member, prospective, embedded, attempt]);
  useEffect(() => {
    if (!metadataEpoch || prospective) return;
    const abort = new AbortController();
    void loadHistory(channel.id, "", abort.signal)
      .then((latest) => {
        if (abort.signal.aborted) return;
        setHistory((current) =>
          current
            ? {
                ...current,
                messages: [
                  ...new Map(
                    [...current.messages, ...latest.messages].map((row) => [
                      row.ts,
                      row,
                    ]),
                  ).values(),
                ],
              }
            : latest,
        );
      })
      .catch(() => {});
    return () => abort.abort();
  }, [channel.id, metadataEpoch, prospective]);
  useEffect(() => {
    if (!history || !forwardRows.length) return;
    setHistory((current) => {
      if (!current) return current;
      const existing = new Set(current.messages.map((item) => item.ts));
      const added = forwardRows.filter((item) => !existing.has(item.ts));
      return added.length
        ? { ...current, messages: [...current.messages, ...added] }
        : current;
    });
    onForwardRowsApplied(forwardRows);
  }, [forwardRows, Boolean(history)]);
  async function loadOlder(seeking?: {
    target: string;
    done: boolean;
    phase: "waiting" | "loading" | "ready";
  }) {
    if (
      !history?.nextCursor ||
      loadingOlder.current ||
      readyScope !== historyScope
    )
      return;
    const owner = controller.current;
    const signal = owner?.signal;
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
        if (signal?.aborted || (seeking && seek.current !== seeking)) return;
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
      setHistory((current) => {
        if (!current) return current;
        const present = new Set(current.messages.map((item) => item.ts));
        return {
          ...result,
          messages: [
            ...current.messages,
            ...result.messages.filter((item) => !present.has(item.ts)),
          ],
        };
      });
    } catch (reason: unknown) {
      if (!signal?.aborted && (!seeking || seek.current === seeking))
        setOlderError(
          reason instanceof Error ? reason.message : "History unavailable.",
        );
    } finally {
      if (owner === controller.current && !signal?.aborted) {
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
  useLayoutEffect(() => {
    seek.current =
      messageTarget && !initialThread
        ? { target: messageTarget, done: false, phase: "waiting" }
        : null;
  }, [navigationEpoch, messageTarget, initialThread]);
  useLayoutEffect(() => {
    const pendingSeek = seek.current;
    if (!pendingSeek || pendingSeek.done || readyScope !== historyScope) return;
    if (error || olderError) {
      pendingSeek.done = true;
      if (error) setError("History unavailable.");
      if (olderError) setOlderError("History unavailable.");
      onMessageUnavailable();
      return;
    }
    if (!history) return;
    if (pendingSeek.phase === "waiting") {
      if (loadingOlder.current) return;
      pendingSeek.phase = "loading";
      const owner = controller.current;
      loadingOlder.current = true;
      setOlderLoading(true);
      const reactionEpoch = reactionRead.current.reactionReadEpoch();
      void loadHistory(channel.id, "", owner?.signal)
        .then((latest) => {
          if (
            owner !== controller.current ||
            owner?.signal.aborted ||
            seek.current !== pendingSeek
          )
            return;
          seenCursors.current = new Set(
            latest.nextCursor ? [latest.nextCursor] : [],
          );
          reactionRead.current.onReactionRead(latest.messages, reactionEpoch);
          setHistory((current) => {
            if (!current) return current;
            const existing = new Set(current.messages.map((item) => item.ts));
            return {
              ...latest,
              messages: [
                ...current.messages,
                ...latest.messages.filter((item) => !existing.has(item.ts)),
              ],
            };
          });
          pendingSeek.phase = "ready";
        })
        .catch(() => {
          if (
            owner === controller.current &&
            !owner?.signal.aborted &&
            seek.current === pendingSeek
          )
            setOlderError("History unavailable.");
        })
        .finally(() => {
          if (owner === controller.current && !owner?.signal.aborted) {
            loadingOlder.current = false;
            setOlderLoading(false);
          }
        });
      return;
    }
    if (pendingSeek.phase !== "ready") return;
    const stored = history.messages.find(
      (item) => item.ts === pendingSeek.target,
    );
    if (stored) {
      const row = resolveMessage(stored);
      if (
        !row ||
        (row.deleted && row.reply_count < 1) ||
        (row.thread_ts && row.thread_ts !== row.ts)
      ) {
        pendingSeek.done = true;
        onMessageUnavailable();
        return;
      }
      const element = [
        ...(timeline.current?.querySelectorAll<HTMLElement>(
          "[data-message-ts]",
        ) ?? []),
      ].find((item) => item.dataset.messageTs === pendingSeek.target);
      if (element) {
        pendingSeek.done = true;
        skipSeekScroll.current = true;
        element.scrollIntoView({ block: "center" });
        highlightTarget(element);
      }
    } else if (!history.nextCursor) {
      pendingSeek.done = true;
      onMessageUnavailable();
    } else if (!olderLoading) void loadOlder(pendingSeek);
  }, [
    history,
    olderLoading,
    olderError,
    error,
    navigationEpoch,
    messageTarget,
    initialThread,
    readyScope,
    historyScope,
  ]);
  const byTimestamp = new Map((history?.messages ?? []).map((m) => [m.ts, m]));
  if (history)
    for (const posted of composer.confirmed)
      if (!byTimestamp.has(posted.ts)) byTimestamp.set(posted.ts, posted);
  for (const [ts, message] of byTimestamp) {
    const parent = threadParent(ts);
    if (parent?.deleted) byTimestamp.set(ts, parent);
    // A loaded thread parent is current; the API omits reply_count at zero.
    else if (!message.deleted && parent)
      byTimestamp.set(ts, {
        ...message,
        reply_count: parent.reply_count ?? 0,
        thread_ts: parent.thread_ts,
      });
  }
  const messages = [...byTimestamp.values()]
    .map(resolveMessage)
    // A deleted root stays in channel history only while live replies retain it.
    .filter(
      (message): message is Message =>
        message !== null && !(message.deleted && message.reply_count < 1),
    )
    .sort((a, b) =>
      microseconds(a.ts) < microseconds(b.ts)
        ? -1
        : microseconds(a.ts) > microseconds(b.ts)
          ? 1
          : 0,
    );
  const lastTs = messages.at(-1)?.ts;
  const firstUnread =
    unreadBoundary === null || embedded
      ? -1
      : messages.findIndex(
          (item) =>
            !item.deleted &&
            !item.subtype &&
            item.user !== currentUserId &&
            microseconds(item.ts) > microseconds(unreadBoundary),
        );
  const newCount =
    firstUnread < 0
      ? 0
      : messages
          .slice(firstUnread)
          .filter(
            (item) =>
              !item.deleted && !item.subtype && item.user !== currentUserId,
          ).length;
  useEffect(() => {
    if (skipSeekScroll.current) {
      skipSeekScroll.current = false;
      return;
    }
    if (!seek.current || seek.current.done)
      if (timeline.current)
        timeline.current.scrollTop = timeline.current.scrollHeight;
  }, [lastTs]);
  useEffect(() => {
    skipSeekScroll.current = false;
  });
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
  const isDm = Boolean(channel.is_im || channel.is_mpim);
  const otherIds = (channel.members ?? []).filter((id) => id !== currentUserId);
  const isSelf = Boolean(
    channel.is_im &&
    channel.members?.length === 1 &&
    channel.members[0] === currentUserId,
  );
  const profileUser = channel.is_im
    ? users.find((user) => user.id === (otherIds[0] ?? currentUserId))
    : undefined;
  // New message (embedded): keep the composer live while the picked
  // conversation's history loads, so typed text is never dropped.
  const writable =
    (prospective || embedded || Boolean(history)) &&
    channel.is_member &&
    !channel.is_archived;
  useLayoutEffect(() => {
    if (
      embedded &&
      writable &&
      !composer.pending &&
      document.activeElement === document.body
    )
      editor.current?.focus();
  }, [embedded, writable, composer.pending, channel.id, channel.name]);
  return (
    <>
      {!embedded ? (
        <>
          {/* Parity batch 4: header, notifications, search, actions, tabs. */}
          <ChannelHeader
            channel={channel}
            users={users}
            currentUserId={currentUserId}
            notificationDefault={notificationDefault}
            onDetails={onDetails}
            onDetailsTab={onDetailsTab}
            onOpenMessage={onOpenMessage}
            onManage={onManage}
            onViewProfile={setProfileId}
          />
        </>
      ) : null}
      <div className="channel-body">
        <div className="channel-column">
          <section
            ref={timeline}
            className="timeline"
            aria-label={`Messages in ${isDm ? "" : "#"}${channel.name}`}
            onKeyDown={(event) => {
              // Esc marks the conversation read, as in Slack.
              if (
                event.key === "Escape" &&
                !event.defaultPrevented &&
                onMarkRead &&
                !(event.target as HTMLElement).closest(
                  "[role=menu],[contenteditable=true],input,textarea,[role=alertdialog]",
                )
              )
                onMarkRead();
            }}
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
                    <button onClick={() => void loadOlder()}>
                      Retry older messages
                    </button>
                  </>
                ) : null}
              </div>
            ) : null}
            {history && !history.nextCursor && !olderLoading ? (
              <div
                className={`empty-channel${isDm ? " dm-intro" : ""}${channel.is_mpim ? " group-intro" : ""}`}
              >
                {channel.is_mpim ? (
                  <>
                    <div className="group-intro-avatars" aria-hidden="true">
                      {otherIds.map((id) => (
                        <div className="dm-intro-avatar" key={id}>
                          {(
                            users.find((user) => user.id === id)?.real_name ??
                            id
                          )
                            .slice(0, 1)
                            .toUpperCase()}
                        </div>
                      ))}
                    </div>
                    <p className="group-intro-copy">
                      This is the very beginning of your direct message history
                      with{" "}
                      {otherIds.map((id, index) => (
                        <span key={id}>
                          {index > 0
                            ? index === otherIds.length - 1
                              ? " and "
                              : ", "
                            : ""}
                          <button
                            className="group-intro-mention"
                            onClick={(event) => {
                              profileOpener.current = event.currentTarget;
                              setProfileId(id);
                            }}
                          >
                            @
                            {users.find((user) => user.id === id)?.real_name ??
                              id}
                          </button>
                        </span>
                      ))}
                      .
                    </p>
                  </>
                ) : (
                  <>
                    <div className={isDm ? "dm-intro-heading" : undefined}>
                      {isDm ? (
                        <div className="dm-intro-avatar" aria-hidden="true">
                          {channel.name.slice(0, 1).toUpperCase()}
                        </div>
                      ) : null}
                      <h2>
                        {!isDm ? <Icon name="hash" /> : null}
                        {isSelf ? `${channel.name} (you)` : channel.name}
                      </h2>
                    </div>
                    <p>
                      {isSelf ? (
                        <>
                          <strong>This is your space.</strong> Draft messages,
                          list your to-dos, or keep links and files handy. You
                          can also talk to yourself here, but please bear in
                          mind you’ll have to supply both sides of the
                          conversation.
                        </>
                      ) : isDm ? (
                        profileUser && otherIds.length ? (
                          `This conversation is just between ${profileUser.real_name} and you. Check out their profile to learn more about them.`
                        ) : (
                          "This is the beginning of your direct message history."
                        )
                      ) : (
                        // B1 (CH9): Slack's channel intro.
                        <>
                          {channel.creator === currentUserId
                            ? "You"
                            : (users.find((user) => user.id === channel.creator)
                                ?.real_name ?? "Someone")}{" "}
                          created this channel{" "}
                          {channel.created &&
                          formatDateTime(new Date(channel.created * 1000), {
                            year: "numeric",
                            month: "long",
                            day: "numeric",
                          }) !==
                            formatDateTime(new Date(worldTime * 1000), {
                              year: "numeric",
                              month: "long",
                              day: "numeric",
                            })
                            ? `on ${formatDateTime(new Date(channel.created * 1000), { year: "numeric", month: "long", day: "numeric" })}`
                            : "today"}
                          . This is the very beginning of the{" "}
                          <strong>#{channel.name}</strong> channel.
                        </>
                      )}
                    </p>
                    {!isDm && channel.is_member && !channel.is_archived ? (
                      <div className="channel-intro-cards">
                        <button
                          type="button"
                          onClick={() =>
                            window.dispatchEvent(
                              new CustomEvent("chatter:add-people", {
                                detail: channel.id,
                              }),
                            )
                          }
                        >
                          <Icon name="people" /> Add people to channel
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            onDetailsTab
                              ? onDetailsTab("about")
                              : onDetails(false)
                          }
                        >
                          <Icon name="plus" /> Add channel description
                        </button>
                      </div>
                    ) : null}
                    {isSelf ? (
                      onEditProfile ? (
                        <button onClick={onEditProfile}>Edit Profile</button>
                      ) : (
                        <Unavailable name="Edit Profile">
                          Edit Profile
                        </Unavailable>
                      )
                    ) : null}
                    {profileUser ? (
                      <button
                        ref={profileOpener}
                        onClick={() => setProfileId(profileUser.id)}
                      >
                        {isSelf ? "View your profile" : "View profile"}
                      </button>
                    ) : null}
                  </>
                )}
              </div>
            ) : null}
            {history && newCount > 0 && onMarkRead ? (
              <div className="unread-banner" role="status">
                <span>
                  {newCount} new {newCount === 1 ? "message" : "messages"}
                </span>
                <button onClick={onMarkRead}>Mark as read</button>
              </div>
            ) : null}
            {history && messages.length ? (
              <ol className="message-list" onKeyDown={moveMessageFocus}>
                {messages.map((message, index) => {
                  const author = message.deleted
                    ? undefined
                    : users.find((u) => u.id === message.user);
                  const name =
                    personName(author) ||
                    (!message.deleted ? message.user : "Unknown user");
                  const previous = messages[index - 1];
                  const date = dateOf(message.ts);
                  const day = dayFormat.format(date);
                  const startsDay =
                    !previous || dayFormat.format(dateOf(previous.ts)) !== day;
                  const grouped =
                    previous &&
                    !previous.deleted &&
                    !previous.subtype &&
                    !message.deleted &&
                    !message.subtype &&
                    !startsDay &&
                    index !== firstUnread &&
                    previous.user === message.user &&
                    microseconds(message.ts) - microseconds(previous.ts) <
                      300_000_000n;
                  const unreadDivider =
                    index === firstUnread ? (
                      <div
                        className="new-messages-divider"
                        role="separator"
                        aria-label="New messages"
                      >
                        <span>New messages</span>
                      </div>
                    ) : null;
                  if (!message.deleted && message.subtype)
                    return (
                      <li key={message.ts} className="message-item">
                        {startsDay ? (
                          <div className="day-divider">
                            <span>{day}</span>
                          </div>
                        ) : null}
                        <div
                          className="message-system"
                          data-message-ts={message.ts}
                        >
                          <Icon
                            name={
                              message.subtype === "group_name"
                                ? "people"
                                : "hash"
                            }
                          />
                          <p className="message-text">
                            {name}{" "}
                            {message.subtype === "group_name"
                              ? message.name
                                ? message.old_name
                                  ? `renamed the conversation from “${message.old_name}” to “${message.name}”`
                                  : `named the conversation “${message.name}”`
                                : `removed the conversation name “${message.old_name}”`
                              : message.subtype === "channel_join"
                                ? message.inviter
                                  ? `was added to #${channel.name} by ${personName(users.find((u) => u.id === message.inviter)) || message.inviter}`
                                  : `joined #${channel.name}`
                                : message.subtype === "channel_leave"
                                  ? `left #${channel.name}`
                                  : message.subtype === "channel_archive"
                                    ? "archived the channel"
                                    : message.subtype === "channel_unarchive"
                                      ? "un-archived the channel"
                                      : message.subtype === "channel_name"
                                        ? `renamed the channel to #${message.name}`
                                        : message.subtype === "channel_purpose"
                                          ? message.purpose
                                            ? `set the description to “${message.purpose}”`
                                            : "cleared the description"
                                          : "topic" in message && message.topic
                                            ? `set the topic to “${message.topic}”`
                                            : "cleared the topic"}
                            .{" "}
                            <time
                              dateTime={date.toISOString()}
                              title={formatDateTime(date, {
                                month: "long",
                                day: "numeric",
                                year: "numeric",
                                hour: "numeric",
                                minute: "2-digit",
                              })}
                            >
                              {formatClock(date)}
                            </time>
                          </p>
                        </div>
                      </li>
                    );
                  if (message.deleted)
                    return (
                      <li key={message.ts} className="message-item">
                        {startsDay ? (
                          <div className="day-divider">
                            <span>{day}</span>
                          </div>
                        ) : null}
                        <article
                          className="message-row"
                          data-message-ts={message.ts}
                        >
                          <p className="message-text">
                            This message was deleted.
                          </p>
                          {!embedded && message.reply_count ? (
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
                        </article>
                      </li>
                    );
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
                      {unreadDivider}
                      <article
                        className="message-row"
                        data-message-ts={message.ts}
                        tabIndex={0}
                        aria-label={`Message from ${name}, ${formatClock(date)}.`}
                      >
                        {!grouped ? (
                          <>
                            <button
                              type="button"
                              className={`avatar avatar-${users.findIndex((u) => u.id === message.user) % 5} author-avatar`}
                              aria-hidden="true"
                              tabIndex={-1}
                              onClick={(event) => {
                                if (!message.user) return;
                                profileOpener.current = event.currentTarget;
                                setProfileId(message.user);
                              }}
                            >
                              {name
                                .split(" ")
                                .map((s) => s[0])
                                .slice(0, 2)
                                .join("")}
                            </button>
                            <div className="message-meta">
                              <strong>
                                <button
                                  type="button"
                                  className="author-name"
                                  onClick={(event) => {
                                    if (!message.user) return;
                                    profileOpener.current = event.currentTarget;
                                    setProfileId(message.user);
                                  }}
                                >
                                  {name}
                                </button>
                              </strong>
                              {statusOf(author) ? (
                                <span
                                  className="status-emoji"
                                  title={statusOf(author)!.text}
                                  aria-label={`Status: ${statusOf(author)!.text}`}
                                >
                                  {statusOf(author)!.emoji}
                                </span>
                              ) : null}
                              {author?.is_bot ? (
                                <span className="bot-badge">APP</span>
                              ) : null}
                              <time
                                dateTime={date.toISOString()}
                                title={formatDateTime(date, {
                                  month: "long",
                                  day: "numeric",
                                  year: "numeric",
                                  hour: "numeric",
                                  minute: "2-digit",
                                })}
                              >
                                {formatClock(date)}
                              </time>
                            </div>
                          </>
                        ) : (
                          <time
                            className="grouped-time"
                            dateTime={date.toISOString()}
                          >
                            {formatClock(date)}
                          </time>
                        )}
                        <MessageEditor
                          currentUserId={currentUserId}
                          message={message}
                          allowed={
                            !embedded &&
                            writable &&
                            message.user === currentUserId
                          }
                          state={messageMutation(message.ts)}
                          onEdit={(text, blocks, removeForward) =>
                            onChangeMessage(
                              message,
                              text,
                              blocks,
                              removeForward,
                            )
                          }
                          onForward={
                            !embedded && canForwardMessage(channel, message)
                              ? (opener) => onForward(message, opener)
                              : undefined
                          }
                          onMarkUnread={
                            !embedded && onMarkUnread
                              ? () => onMarkUnread(message)
                              : undefined
                          }
                          channelId={!embedded ? channel.id : undefined}
                          canPin={writable}
                          replyNotifications={
                            !embedded && message.subscribed !== undefined
                              ? {
                                  following:
                                    followOverrides[message.ts] ??
                                    message.subscribed,
                                  toggle: () => {
                                    const next = !(
                                      followOverrides[message.ts] ??
                                      message.subscribed
                                    );
                                    setFollowOverrides((old) => ({
                                      ...old,
                                      [message.ts]: next,
                                    }));
                                    void setThreadFollowing(
                                      channel.id,
                                      message.ts,
                                      next,
                                    ).catch(() =>
                                      setFollowOverrides((old) => ({
                                        ...old,
                                        [message.ts]: !next,
                                      })),
                                    );
                                  },
                                }
                              : undefined
                          }
                          onForwardSource={onForwardSource}
                          extraItems={
                            !embedded &&
                            writable &&
                            message.broadcast &&
                            message.user === currentUserId
                              ? [
                                  {
                                    key: "unbroadcast",
                                    label: "Remove reply from channel…",
                                    run: () => setRemovingCopy(message),
                                  },
                                ]
                              : undefined
                          }
                          onDelete={() => onChangeMessage(message)}
                          users={users}
                          channels={channels}
                          onUser={(id) => {
                            if (
                              document.activeElement instanceof
                              HTMLButtonElement
                            )
                              profileOpener.current = document.activeElement;
                            setProfileId(id);
                          }}
                          onChannel={onMessageChannel}
                          hoverActions={
                            !embedded ? (
                              <>
                                <ReactionPicker
                                  {...reactionControls(message)}
                                />
                                <button
                                  className="thread-action"
                                  aria-label="Reply in thread"
                                  title="Reply in thread"
                                  onClick={(event) =>
                                    openThread(
                                      message.broadcast && message.thread_ts
                                        ? message.thread_ts
                                        : message.ts,
                                      event.currentTarget,
                                    )
                                  }
                                >
                                  <Icon name="chat" />
                                </button>
                              </>
                            ) : undefined
                          }
                        />
                        <ReactionChips
                          {...reactionControls(message)}
                          disabled={
                            embedded || reactionControls(message).disabled
                          }
                        />
                        {message.broadcast && message.thread_ts ? (
                          <div className="broadcast-context">
                            Replied to a thread ·{" "}
                            <button
                              type="button"
                              disabled={embedded}
                              onClick={(event) =>
                                openThread(
                                  message.thread_ts!,
                                  event.currentTarget,
                                )
                              }
                            >
                              View thread
                            </button>
                          </div>
                        ) : null}
                        {!embedded && message.reply_count ? (
                          <button
                            className="reply-count"
                            onClick={(event) =>
                              openThread(message.ts, event.currentTarget)
                            }
                          >
                            {message.reply_count}{" "}
                            {message.reply_count === 1 ? "reply" : "replies"}
                            {message.latest_reply ? (
                              <span className="reply-last">
                                {" "}
                                ·{" "}
                                {lastReplyLabel(
                                  message.latest_reply,
                                  worldTime,
                                )}
                              </span>
                            ) : null}
                          </button>
                        ) : null}
                      </article>
                    </li>
                  );
                })}
              </ol>
            ) : null}
          </section>
          {!embedded &&
          !prospective &&
          !isDm &&
          (channel.is_archived || !channel.is_member) ? (
            <div
              className="channel-preview-footer"
              role="region"
              aria-label="Channel preview"
            >
              <p>
                You are viewing <strong>#{channel.name}</strong>
                {channel.is_archived ? ", an archived channel" : ""}
              </p>
              <div className="channel-preview-actions">
                <button type="button" onClick={() => onDetails(false)}>
                  Details
                </button>
                {onManage && (channel.is_archived || !channel.is_private) ? (
                  <button
                    type="button"
                    className="primary"
                    onClick={() =>
                      void onManage(
                        channel.is_archived ? "unarchive" : "join",
                        { channel: channel.id },
                      )
                    }
                  >
                    {channel.is_archived ? "Unarchive channel" : "Join channel"}
                  </button>
                ) : null}
              </div>
            </div>
          ) : (
            <div className="composer-area">
              {composer.draftStatus}
              {composer.error ? (
                <p className="send-error" role="alert">
                  {composer.error}
                </p>
              ) : null}
              <form
                className={`composer${composer.pending ? " is-sending" : ""}`}
                onSubmit={(event) => {
                  event.preventDefault();
                  if (writable && !composer.pending && !composer.sendDisabled)
                    onSend();
                }}
              >
                <RichEditor
                  currentUserId={currentUserId}
                  editorRef={editor}
                  autoFocus={focusComposer}
                  label={
                    isSelf
                      ? "Jot something down"
                      : `Message ${isDm ? "" : "#"}${channel.name}`
                  }
                  placeholder={
                    isSelf
                      ? "Jot something down"
                      : `Message ${isDm ? "" : "#"}${channel.name}`
                  }
                  text={composer.draft}
                  blocks={composer.blocks}
                  messageLink={composer.messageLink}
                  onRemoveLinkPreview={composer.onRemoveLinkPreview}
                  users={users}
                  channels={channels}
                  onChange={onDraft}
                  onSend={() => {
                    if (!composer.sendDisabled) onSend();
                  }}
                  disabled={!writable || composer.pending}
                  describedBy="composer-help"
                  conversation={channel}
                  manageDrafts={!prospective && !embedded}
                  onEditLast={() => {
                    const own = [...messages]
                      .reverse()
                      .find(
                        (item) =>
                          !item.deleted &&
                          !item.subtype &&
                          item.user === currentUserId,
                      );
                    return editLastMessage(
                      timeline.current,
                      "[data-message-ts]",
                      own?.ts,
                    );
                  }}
                  attach={
                    composer.onAttach ? (
                      <AttachButton
                        disabled={!writable || composer.pending}
                        onFiles={composer.onAttach}
                        channels={channels}
                        channelId={channel.id}
                        currentUserId={currentUserId}
                      />
                    ) : undefined
                  }
                  actions={
                    editActions ?? (
                      <>
                        <button
                          className="send-button"
                          type="submit"
                          aria-label="Send now"
                          disabled={
                            !writable ||
                            (!hasRichContent(composer.draft, composer.blocks) &&
                              !composer.files?.some(
                                (f) => f.status === "ready",
                              )) ||
                            Boolean(
                              composer.files?.some(
                                (f) => f.status === "uploading",
                              ),
                            ) ||
                            composer.pending ||
                            composer.sendDisabled
                          }
                        >
                          <Icon name="send" />
                        </button>
                        {scheduleAction}
                      </>
                    )
                  }
                >
                  <PendingChips
                    items={composer.files ?? []}
                    onRemove={(id) => composer.onRemoveFile?.(id)}
                  />
                </RichEditor>
              </form>
              <p id="composer-help" className="composer-help">
                {composer.pending ? (
                  <span role="status">Sending…</span>
                ) : channel.is_archived ? (
                  "This channel is archived. Open details to unarchive it."
                ) : !channel.is_member ? (
                  "You are not a member. Open channel details to join."
                ) : preferences().enter_behavior === "newline" ? (
                  <>
                    <strong>⌘/Ctrl + Enter</strong> to send ·{" "}
                    <strong>Enter</strong> for a new line
                  </>
                ) : (
                  <>
                    <strong>Enter</strong> to send ·{" "}
                    <strong>Shift + Enter</strong> for a new line
                  </>
                )}
              </p>
            </div>
          )}
        </div>
        {profileId ? (
          <section
            className="people-view"
            aria-label="Profile"
            onKeyDown={(event) => {
              if (event.key === "Escape") {
                setProfileId(undefined);
                profileOpener.current?.focus();
              }
            }}
          >
            <header>
              <button
                autoFocus
                onClick={() => {
                  setProfileId(undefined);
                  profileOpener.current?.focus();
                }}
              >
                Close profile
              </button>
              <h1>Profile</h1>
            </header>
            {profileError ? (
              <p role="alert">{profileError}</p>
            ) : profile ? (
              <Profile
                user={profile}
                currentUserId={currentUserId}
                worldTime={worldTime}
                onMessage={onMessagePerson}
                existingDm={existingDm}
              />
            ) : (
              <p role="status">Loading profile…</p>
            )}
          </section>
        ) : null}
        {thread ? (
          <ThreadView
            key={thread}
            channel={channel.id}
            root={thread}
            users={users}
            channels={channels}
            onUser={(id) => {
              if (document.activeElement instanceof HTMLButtonElement)
                profileOpener.current = document.activeElement;
              setProfileId(id);
            }}
            onChannel={onMessageChannel}
            currentUserId={currentUserId}
            resolveMessage={resolveMessage}
            messageMutation={messageMutation}
            onChangeMessage={onChangeMessage}
            onForward={embedded ? undefined : onForward}
            messageTarget={
              threadIntent.current.enabled && thread === initialThread
                ? messageTarget
                : null
            }
            navigationEpoch={threadNavigationEpoch.current}
            onMessageUnavailable={onMessageUnavailable}
            onForwardSource={onForwardSource}
            messageEpoch={messageEpoch + metadataEpoch + copyEpoch}
            reactionControls={reactionControls}
            reactionReadEpoch={reactionReadEpoch}
            onReactionRead={onReactionRead}
            writable={writable}
            lockedReason={
              channel.is_archived
                ? "This channel is archived."
                : !channel.is_member
                  ? `Join #${channel.name} to reply.`
                  : undefined
            }
            composer={threadComposer(thread)}
            onDraft={(text, blocks) => onThreadDraft(thread, text, blocks)}
            onSend={() => onThreadSend(thread)}
            scheduleAction={threadScheduleAction?.(thread)}
            onClose={closeThread}
            onParent={onThreadParent}
            onBroadcastChange={(updated) => applyChannelCopy(updated)}
          />
        ) : null}
        {removingCopy ? (
          <RemoveFromChannelDialog
            message={removingCopy}
            users={users}
            channels={channels}
            currentUserId={currentUserId}
            onCancel={() => setRemovingCopy(null)}
            onRemove={() => {
              const target = removingCopy;
              setRemovingCopy(null);
              void setReplyChannelCopy(channel.id, target.ts, false).then(
                (updated) => applyChannelCopy(updated, true),
                () => {},
              );
            }}
          />
        ) : null}
      </div>
    </>
  );
}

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
import { ThreadView } from "./ThreadView";
import { MessageEditor, type MessageMutation } from "./MessageEditor";
import { RichEditor } from "./RichEditor";
import { hasRichContent, type RichBlocks } from "./rich-text";

type Props = {
  initialThread?: string;
  embedded?: boolean;
  prospective?: boolean;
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
  ): Promise<boolean>;
  onMessageChannel(id: string): void;
  messageEpoch: number;
  metadataEpoch: number;
  onMessagePerson(id: string): void;
  existingDm: ExistingDm;
  onDetails(members: boolean): void;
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
    sendDisabled?: boolean;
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
  initialThread,
  embedded = false,
  prospective = false,
  channel,
  users,
  channels,
  currentUserId,
  worldTime,
  resolveMessage,
  messageMutation,
  onChangeMessage,
  onMessageChannel,
  messageEpoch,
  metadataEpoch,
  onMessagePerson,
  existingDm,
  onDetails,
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
}: Props) {
  const reactionRead = useRef({ reactionReadEpoch, onReactionRead });
  reactionRead.current = { reactionReadEpoch, onReactionRead };
  const [profileId, setProfileId] = useState<string>();
  const [profile, setProfile] = useState<User>();
  const [profileError, setProfileError] = useState("");
  const profileOpener = useRef<HTMLButtonElement>(null);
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
  const [thread, setThread] = useState<string | undefined>(initialThread);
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
  const editor = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let active = true;
    const abort = new AbortController();
    controller.current = abort;
    seenCursors.current = new Set();
    setHistory(undefined);
    setError("");
    if (embedded && !channel.is_member) {
      setError(
        "This channel is unavailable until you join it from the channel directory.",
      );
      return () => {
        active = false;
        abort.abort();
      };
    }
    if (prospective) {
      setHistory({ messages: [], hasMore: false, nextCursor: "" });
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
    if (parent?.deleted) byTimestamp.set(ts, parent);
    else if (!message.deleted && parent && parent.reply_count !== undefined)
      byTimestamp.set(ts, {
        ...message,
        reply_count: parent.reply_count,
        thread_ts: parent.thread_ts,
      });
  }
  const messages = [...byTimestamp.values()]
    .map(resolveMessage)
    .filter((message): message is Message => message !== null)
    .sort((a, b) =>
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
  const writable =
    (prospective || Boolean(history)) &&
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
          <header className="channel-header">
            <Unavailable name="Star channel">
              <Icon name="star" />
            </Unavailable>
            <h1>
              <button
                className="channel-title-button"
                onClick={() => onDetails(false)}
                aria-label={`Details for ${channel.name}`}
              >
                {!isDm ? (
                  <Icon name={channel.is_private ? "lock" : "hash"} />
                ) : null}
                {channel.name}
              </button>
            </h1>
            {channel.topic?.value ? (
              <p className="channel-topic">{channel.topic.value}</p>
            ) : null}
            <div className="channel-header-tools">
              <button
                className="member-count"
                aria-label={`${channel.num_members} members`}
                onClick={() => onDetails(true)}
              >
                <Icon name="people" />
                {channel.num_members}
              </button>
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
        </>
      ) : null}
      <div className="channel-body">
        <div className="channel-column">
          <section
            ref={timeline}
            className="timeline"
            aria-label={`Messages in ${isDm ? "" : "#"}${channel.name}`}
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
            (isDm || !messages.length) ? (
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
                        "This channel has no messages yet. Write the first message below."
                      )}
                    </p>
                    {isSelf ? (
                      <Unavailable name="Edit Profile">
                        Edit Profile
                      </Unavailable>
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
            {history && messages.length ? (
              <ol className="message-list">
                {messages.map((message, index) => {
                  const author = message.deleted
                    ? undefined
                    : users.find((u) => u.id === message.user);
                  const name =
                    author?.real_name ||
                    author?.name ||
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
                    previous.user === message.user &&
                    microseconds(message.ts) - microseconds(previous.ts) <
                      300_000_000n;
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
                              : message.subtype === "channel_name"
                                ? `renamed the channel to #${message.name}`
                                : message.subtype === "channel_purpose"
                                  ? message.purpose
                                    ? `set the description to “${message.purpose}”`
                                    : "cleared the description"
                                  : message.topic
                                    ? `set the topic to “${message.topic}”`
                                    : "cleared the topic"}
                            .{" "}
                            <time
                              dateTime={date.toISOString()}
                              title={date.toLocaleString()}
                            >
                              {timeFormat.format(date)}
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
                        <MessageEditor
                          currentUserId={currentUserId}
                          message={message}
                          allowed={
                            !embedded &&
                            writable &&
                            message.user === currentUserId
                          }
                          state={messageMutation(message.ts)}
                          onEdit={(text, blocks) =>
                            onChangeMessage(message, text, blocks)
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
                        />
                        <ReactionChips
                          {...reactionControls(message)}
                          disabled={
                            embedded || reactionControls(message).disabled
                          }
                        />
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
                        {!embedded ? (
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
                          </div>
                        ) : null}
                      </article>
                    </li>
                  );
                })}
              </ol>
            ) : null}
          </section>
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
                users={users}
                channels={channels}
                onChange={onDraft}
                onSend={() => {
                  if (!composer.sendDisabled) onSend();
                }}
                disabled={!writable || composer.pending}
                describedBy="composer-help"
                actions={
                  editActions ?? (
                    <>
                      <button
                        className="send-button"
                        type="submit"
                        aria-label="Send message"
                        disabled={
                          !writable ||
                          !hasRichContent(composer.draft, composer.blocks) ||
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
              />
            </form>
            <p id="composer-help" className="composer-help">
              {composer.pending ? (
                <span role="status">Sending…</span>
              ) : channel.is_archived ? (
                "This channel is archived. Open details to unarchive it."
              ) : !channel.is_member ? (
                "You are not a member. Open channel details to join."
              ) : (
                <>
                  <strong>Enter</strong> to send ·{" "}
                  <strong>Shift + Enter</strong> for a new line
                </>
              )}
            </p>
          </div>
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
            messageEpoch={messageEpoch}
            reactionControls={reactionControls}
            reactionReadEpoch={reactionReadEpoch}
            onReactionRead={onReactionRead}
            writable={writable}
            composer={threadComposer(thread)}
            onDraft={(text, blocks) => onThreadDraft(thread, text, blocks)}
            onSend={() => onThreadSend(thread)}
            scheduleAction={threadScheduleAction?.(thread)}
            onClose={closeThread}
            onParent={onThreadParent}
          />
        ) : null}
      </div>
    </>
  );
}

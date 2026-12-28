import { useEffect, useRef, useState } from "react";
import {
  ApiRejection,
  getPermalink,
  type Channel,
  type ForwardSnapshot,
  type LiveMessage,
  type MessageTarget,
  type ScheduleClock,
  type ScheduleDate,
  type User,
} from "./api";
import { ScheduleButton } from "./Scheduling";
import { RichEditor } from "./RichEditor";
import { RichMessage } from "./RichMessage";
import { Icon } from "./icons";
import { hasRichContent, type RichBlocks } from "./rich-text";
import { formatShortDateTime, personName } from "./identity-display";

export function canForwardMessage(
  channel: Channel | undefined,
  message: LiveMessage,
): boolean {
  return (
    channel !== undefined &&
    channel.is_member &&
    !channel.is_mpim &&
    !message.subtype
  );
}

export function ForwardQuote({
  snapshot,
  users,
  channels,
  currentUserId,
  onUser,
  onChannel,
  onSource,
}: {
  snapshot: ForwardSnapshot;
  users?: User[];
  channels?: Channel[];
  currentUserId?: string;
  onUser?(id: string): void;
  onChannel?(id: string, ts?: string): void;
  onSource?(snapshot: MessageTarget, opener: HTMLButtonElement): void;
}) {
  const author = users?.find((item) => item.id === snapshot.user);
  const source = channels?.find((item) => item.id === snapshot.channel);
  const child = Boolean(
    snapshot.thread_ts && snapshot.thread_ts !== snapshot.ts,
  );
  const label =
    snapshot.kind === "channel" && snapshot.is_private && !source?.is_member
      ? "Private channel"
      : snapshot.label;
  const footer =
    snapshot.kind === "im"
      ? "Direct Message"
      : `${child ? "From a thread in " : snapshot.thread_ts ? "Thread in " : "Posted in "}${snapshot.is_private || child ? "" : "#"}${label}${source?.is_archived ? " (archived)" : ""}`;
  const time = formatShortDateTime(
    new Date(Number(snapshot.ts.split(".")[0]) * 1000),
  );
  const authorName = personName(author) ?? snapshot.author_name;
  return (
    <div className="forward-quote">
      <div>
        <strong>
          {snapshot.origin_deleted ? (
            "Slack"
          ) : author && onUser ? (
            <button
              type="button"
              className="forward-link"
              onClick={() => onUser(snapshot.user)}
            >
              {authorName}
            </button>
          ) : (
            authorName
          )}
        </strong>
        {" · "}
        {onSource ? (
          <button
            type="button"
            className="forward-link"
            onClick={(event) => onSource(snapshot, event.currentTarget)}
          >
            {time}
          </button>
        ) : (
          time
        )}
      </div>
      <RichMessage
        text={snapshot.text}
        blocks={snapshot.blocks}
        users={users}
        channels={channels}
        currentUserId={currentUserId}
        onUser={onUser}
        onChannel={onChannel}
      />
      <div className="forward-footer">
        {onSource ? (
          <button
            type="button"
            className="forward-link"
            onClick={(event) => onSource(snapshot, event.currentTarget)}
          >
            {snapshot.kind === "channel" && snapshot.is_private ? (
              <Icon name="lock" />
            ) : null}
            {footer}
          </button>
        ) : (
          <span>
            {snapshot.kind === "channel" && snapshot.is_private ? (
              <Icon name="lock" />
            ) : null}
            {footer}
          </span>
        )}
      </div>
    </div>
  );
}

export function Forwarding({
  snapshot,
  sourceChannel,
  sourceTs,
  sourceKind,
  sourcePrivate,
  users,
  channels,
  currentUserId,
  unknown,
  unknownDestination,
  unknownScheduledId,
  initialText,
  initialBlocks,
  clock,
  onClose,
  onSend,
  onSchedule,
  onCheck,
}: {
  snapshot: ForwardSnapshot;
  sourceChannel: string;
  sourceTs: string;
  sourceThreadTs: string | null;
  sourceKind: "im" | "channel";
  sourcePrivate: boolean;
  users: User[];
  channels: Channel[];
  currentUserId: string;
  unknown: boolean;
  unknownDestination?: string;
  unknownScheduledId?: string;
  initialText?: string;
  initialBlocks?: RichBlocks | null;
  clock?: ScheduleClock;
  onClose(): void;
  onSend(
    channel: string,
    text: string,
    blocks: RichBlocks | null,
  ): Promise<string | null>;
  onSchedule(
    channel: string,
    text: string,
    blocks: RichBlocks | null,
    when: ScheduleDate,
    id: string,
  ): Promise<void>;
  onCheck(channel: string): Promise<string | null>;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const discardDialog = useRef<HTMLDialogElement>(null);
  const [confirmDiscard, setConfirmDiscard] = useState(false);
  const lock = useRef(false);
  const mounted = useRef(true);
  const [search, setSearch] = useState(
    () => channels.find((item) => item.id === unknownDestination)?.name ?? "",
  );
  const [destination, setDestination] = useState(unknownDestination ?? "");
  const [highlight, setHighlight] = useState(0);
  const [text, setText] = useState(initialText ?? "");
  const [blocks, setBlocks] = useState<RichBlocks | null>(
    initialBlocks ?? null,
  );
  const scheduleId = useRef(unknownScheduledId ?? crypto.randomUUID());
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const source = channels.find(
    (item) => item.id === sourceChannel && item.is_member,
  );
  const toInput = useRef<HTMLInputElement>(null);
  useEffect(() => {
    mounted.current = true;
    dialog.current?.showModal();
    toInput.current?.focus();
    return () => {
      mounted.current = false;
    };
  }, []);
  useEffect(() => {
    if (confirmDiscard) discardDialog.current?.showModal();
  }, [confirmDiscard]);
  function close() {
    dialog.current?.close();
    onClose();
  }
  function requestClose() {
    if (pending || lock.current) return;
    if (!unknown && hasRichContent(text, blocks)) setConfirmDiscard(true);
    else close();
  }
  function keepEditing() {
    discardDialog.current?.close();
    setConfirmDiscard(false);
  }
  async function submit() {
    if (lock.current || unknown || !destination) return;
    lock.current = true;
    setPending(true);
    setError("");
    const result = await onSend(destination, text, blocks);
    lock.current = false;
    if (mounted.current) {
      setPending(false);
      if (result) setError(result);
    }
  }
  async function schedule(when: ScheduleDate) {
    if (lock.current || unknown || !destination)
      throw new Error("Forward action unavailable.");
    lock.current = true;
    setPending(true);
    setError("");
    try {
      await onSchedule(destination, text, blocks, when, scheduleId.current);
    } catch (reason) {
      if (mounted.current)
        setError(
          reason instanceof ApiRejection
            ? `Schedule rejected: ${reason.message}.`
            : "Schedule outcome unknown. Check Scheduled before trying again.",
        );
      throw reason;
    } finally {
      lock.current = false;
      if (mounted.current) setPending(false);
    }
  }
  async function checkDestination() {
    if (lock.current || !destination) return;
    lock.current = true;
    setPending(true);
    setError("");
    const result = await onCheck(destination);
    lock.current = false;
    if (mounted.current) {
      setPending(false);
      if (result) setError(result);
    }
  }
  async function copyLink() {
    if (!source) {
      setError("Original conversation is unavailable.");
      return;
    }
    // MS8: the same workspace permalink as the message's Copy link.
    try {
      await navigator.clipboard.writeText(
        await getPermalink(sourceChannel, sourceTs),
      );
      setError("Link copied.");
    } catch {
      setError("Could not copy link.");
    }
  }
  const heading =
    sourceKind === "im" || sourcePrivate
      ? "Forward this private message"
      : "Forward this message";
  const destinationLabel = (channel: Channel) => {
    if (!channel.is_im)
      return `${channel.is_private ? "🔒" : "#"} ${channel.name}`;
    const members = channel.members?.filter((id) => id !== currentUserId) ?? [];
    const ids = members.length ? members : [currentUserId];
    return (
      ids
        .map((id) => personName(users.find((item) => item.id === id)) || id)
        .join(", ") + (members.length ? "" : " (you)")
    );
  };
  // MS7: the listbox is open before typing, with your own DM ("<you> (you)") first.
  const isSelf = (c: Channel) =>
    Boolean(c.is_im && !(c.members ?? []).some((id) => id !== currentUserId));
  const matches = channels
    .filter(
      (c) =>
        c.is_member &&
        !c.is_archived &&
        !c.is_mpim &&
        destinationLabel(c).toLowerCase().includes(search.toLowerCase()),
    )
    .sort((a, b) => Number(isSelf(b)) - Number(isSelf(a)));
  const pick = (channel: Channel) => {
    setDestination(channel.id);
    setSearch(destinationLabel(channel));
  };
  return (
    <dialog
      ref={dialog}
      className="forward-dialog"
      aria-label={heading}
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.preventDefault();
          event.stopPropagation();
          if (!confirmDiscard) requestClose();
        }
      }}
      onCancel={(event) => {
        event.preventDefault();
        requestClose();
      }}
    >
      <header>
        <h2>{heading}</h2>
        <button
          type="button"
          disabled={pending}
          onClick={requestClose}
          aria-label="Close"
        >
          ×
        </button>
      </header>
      <label>
        To{" "}
        <input
          ref={toInput}
          autoFocus
          role="combobox"
          aria-label="Search for channel or person"
          aria-expanded={!destination}
          aria-autocomplete="list"
          value={search}
          disabled={pending || unknown}
          onChange={(event) => {
            setSearch(event.target.value);
            setDestination("");
            setHighlight(0);
          }}
          onKeyDown={(event) => {
            if (destination || !matches.length) return;
            if (event.key === "ArrowDown" || event.key === "ArrowUp") {
              event.preventDefault();
              setHighlight(
                (index) =>
                  (index +
                    (event.key === "ArrowDown" ? 1 : matches.length - 1)) %
                  matches.length,
              );
            } else if (event.key === "Enter") {
              event.preventDefault();
              pick(matches[Math.min(highlight, matches.length - 1)]);
            }
          }}
          placeholder="Search for channel or person"
        />
      </label>
      {!destination ? (
        <div
          className="forward-destinations"
          role="listbox"
          aria-label="Search for channel or person"
        >
          {matches.map((c, index) => (
            <button
              type="button"
              role="option"
              aria-selected={index === highlight}
              className={index === highlight ? "highlighted" : undefined}
              key={c.id}
              onMouseEnter={() => setHighlight(index)}
              onClick={() => pick(c)}
            >
              {destinationLabel(c)}
            </button>
          ))}
        </div>
      ) : null}
      <RichEditor
        label="Add a message"
        placeholder="Add a message, if you'd like"
        text={text}
        blocks={blocks}
        onChange={(value, rich) => {
          setText(value);
          setBlocks(rich);
        }}
        users={users}
        channels={channels}
        currentUserId={currentUserId}
        disabled={pending || unknown}
      />
      <ForwardQuote
        snapshot={snapshot}
        users={users}
        channels={channels}
        currentUserId={currentUserId}
      />
      <div className="forward-actions">
        <button type="button" onClick={() => void copyLink()}>
          Copy Link
        </button>
        <ScheduleButton
          clock={clock}
          withinDialog
          label="Schedule for later"
          disabled={pending || unknown || !destination}
          onSchedule={schedule}
        />
        <button
          type="button"
          disabled={pending || unknown || !destination}
          onClick={() => void submit()}
        >
          Forward
        </button>
      </div>
      {pending ? <p role="status">Forwarding…</p> : null}
      {error || unknown ? (
        <p role="alert">
          {error ||
            (unknownScheduledId
              ? "Schedule outcome unknown. Check Scheduled before trying again."
              : "Forward outcome unknown. Check the destination before trying again.")}{" "}
          {unknown && destination ? (
            <button
              type="button"
              disabled={pending}
              onClick={() => void checkDestination()}
            >
              {unknownScheduledId ? "Check Scheduled" : "Check destination"}
            </button>
          ) : null}
        </p>
      ) : null}
      <p className="forward-hint">
        Choose one existing conversation. Group and multiple destinations are
        not available yet.
      </p>
      {confirmDiscard ? (
        <dialog
          ref={discardDialog}
          className="draft-delete"
          role="alertdialog"
          aria-label="Discard this message?"
          onKeyDown={(event) => {
            if (event.key === "Escape") event.stopPropagation();
          }}
          onCancel={(event) => {
            event.preventDefault();
            event.stopPropagation();
            keepEditing();
          }}
        >
          <h2>Discard this message?</h2>
          <div className="draft-delete-actions">
            <button type="button" autoFocus onClick={keepEditing}>
              Keep Editing
            </button>
            <button
              type="button"
              className="draft-confirm-delete"
              onClick={() => {
                discardDialog.current?.close();
                close();
              }}
            >
              Close &amp; Discard
            </button>
          </div>
        </dialog>
      ) : null}
    </dialog>
  );
}

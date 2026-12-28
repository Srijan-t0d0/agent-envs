import { useEffect, useRef, useState, type ReactNode } from "react";
import type { LiveMessage, User, Channel } from "./api";
import { RichEditor } from "./RichEditor";
import { RichMessage } from "./RichMessage";
import {
  containsMessageLink,
  hasRichContent,
  type RichBlocks,
} from "./rich-text";
import { ForwardQuote } from "./Forwarding";
import { MessageFiles } from "./Attachments";
import {
  MessageMenu,
  MessageNotice,
  ToolbarActions,
  useMessageActions,
} from "./MessageMenu";
import { formatClock, personName } from "./identity-display";

export type MessageMutation = {
  pending?: boolean;
  unknown?: boolean;
  error?: string;
};

export function MessageEditor({
  message,
  allowed,
  state,
  onEdit,
  onDelete,
  users,
  channels,
  currentUserId,
  onUser,
  onChannel,
  onForward,
  onForwardSource,
  onMarkUnread,
  channelId,
  canPin,
  hoverActions,
  replyNotifications,
  extraItems,
}: {
  message: LiveMessage;
  allowed: boolean;
  state?: MessageMutation;
  onEdit(
    text: string,
    blocks: RichBlocks | null,
    removeForward?: boolean,
  ): Promise<boolean>;
  onDelete(): Promise<boolean>;
  users?: User[];
  channels?: Channel[];
  currentUserId?: string;
  onUser?(id: string): void;
  onChannel?(id: string, ts?: string): void;
  onForward?(opener: HTMLButtonElement | null): void;
  onForwardSource?(
    snapshot: import("./api").MessageTarget,
    opener: HTMLButtonElement,
  ): void;
  onMarkUnread?(): void;
  /** V6: enables saved / to-do / reminder / copy link (and Pin when canPin). */
  channelId?: string;
  canPin?: boolean;
  /**
   * Parity batch 2: leading hover-toolbar buttons (reaction, reply in thread).
   * When given, this component renders Slack's full hover toolbar
   * (… Forward, Add to-do, More actions); otherwise only More actions.
   */
  hoverActions?: ReactNode;
  replyNotifications?: { following: boolean; toggle(): void } | null;
  /** Passed through to MessageMenu's extraItems slot (B6 thread broadcast items). */
  extraItems?: { key: string; label: string; run(): void; danger?: boolean }[];
}) {
  const [mode, setMode] = useState<"view" | "edit" | "delete">("view");
  const body = useRef<HTMLDivElement>(null);
  const actions = useMessageActions({
    message,
    channelId,
    currentUserId,
    copyText: () =>
      body.current
        ?.querySelector<HTMLElement>(".message-body-text")
        ?.innerText.trim() || message.text,
  });
  const starred = actions.starred;
  const pinnedBy = actions.pinnedBy;
  const conversation = channels?.find((item) => item.id === channelId);
  const pinnerName = (id: string) => {
    const user = users?.find((item) => item.id === id) as
      | (User & { display_name?: string })
      | undefined;
    return id === currentUserId
      ? "you"
      : user?.display_name || user?.real_name || user?.name || id;
  };
  function startEdit() {
    setRemoveForward(false);
    setText(message.text);
    setBlocks(message.blocks ?? null);
    setMode("edit");
  }
  const [text, setText] = useState(message.text);
  const [blocks, setBlocks] = useState<RichBlocks | null>(
    message.blocks ?? null,
  );
  const [removeForward, setRemoveForward] = useState(false);
  const [confirmEmptyDelete, setConfirmEmptyDelete] = useState(false);
  const deleteDialog = useRef<HTMLDialogElement>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const restoreFocus = useRef(false);
  function close() {
    restoreFocus.current = true;
    setMode("view");
  }
  useEffect(() => {
    if (mode === "view" && restoreFocus.current) {
      opener.current?.focus();
      restoreFocus.current = false;
    }
  }, [mode]);
  useEffect(() => {
    if (confirmEmptyDelete) deleteDialog.current?.showModal();
  }, [confirmEmptyDelete]);
  const locked = Boolean(state?.pending || state?.unknown);
  const linkedQuoteRemoved = Boolean(
    message.message_link &&
    !containsMessageLink(text, blocks, message.message_link.permalink),
  );
  const quoteRemoved = removeForward || linkedQuoteRemoved;
  function save() {
    if (locked) return;
    if (!hasRichContent(text, blocks)) {
      if (!message.forward_snapshot) return;
      if (quoteRemoved) {
        setConfirmEmptyDelete(true);
        return;
      }
    }
    void onEdit(text, blocks, quoteRemoved).then((ok) => {
      if (ok) close();
    });
  }
  return (
    <div
      className="message-lifecycle"
      onKeyDown={(event) => {
        if (event.key === "Escape" && mode !== "view" && !confirmEmptyDelete) {
          event.stopPropagation();
          if (!state?.pending) close();
        }
      }}
    >
      {mode === "edit" ? (
        <form
          className="message-edit"
          onSubmit={(event) => {
            event.preventDefault();
            save();
          }}
        >
          <RichEditor
            autoFocus
            variant="edit"
            label="Edit message"
            currentUserId={currentUserId}
            text={text}
            blocks={blocks}
            messageLink={linkedQuoteRemoved ? null : message.message_link}
            users={users}
            channels={channels}
            disabled={locked}
            onChange={(value, rich) => {
              setText(value);
              setBlocks(rich);
            }}
            onSend={() => {
              save();
            }}
            actions={
              <>
                {message.forward_snapshot && !quoteRemoved ? (
                  <button
                    type="button"
                    disabled={locked}
                    onClick={() => setRemoveForward(true)}
                  >
                    Remove forwarded message
                  </button>
                ) : null}
                <button
                  className="message-edit-action"
                  type="button"
                  disabled={state?.pending}
                  onClick={close}
                >
                  Cancel
                </button>
                <button
                  className="message-edit-action"
                  type="submit"
                  disabled={
                    locked ||
                    (!hasRichContent(text, blocks) && !message.forward_snapshot)
                  }
                >
                  Save
                </button>
              </>
            }
          />
          {message.forward_snapshot && !quoteRemoved ? (
            <ForwardQuote
              snapshot={message.forward_snapshot}
              users={users}
              channels={channels}
              currentUserId={currentUserId}
              onUser={onUser}
              onChannel={onChannel}
              onSource={onForwardSource}
            />
          ) : null}
        </form>
      ) : (
        <div className="message-text" ref={body}>
          {pinnedBy ? (
            <div className="message-pin-marker">
              Pinned by {pinnerName(pinnedBy)}
            </div>
          ) : null}
          {starred ? (
            <div className="message-saved-marker">
              {actions.isTodo
                ? actions.todoDone
                  ? "Completed to-do"
                  : "To-do"
                : "Saved for later"}
            </div>
          ) : null}
          <div className="message-body-text">
            <RichMessage
              currentUserId={currentUserId}
              text={message.text}
              blocks={message.blocks}
              users={users}
              channels={channels}
              onUser={onUser}
              onChannel={onChannel}
              messageLink={message.message_link}
              onMessageLink={onForwardSource}
            />
          </div>
          {message.forward_snapshot ? (
            <ForwardQuote
              snapshot={message.forward_snapshot}
              users={users}
              channels={channels}
              currentUserId={currentUserId}
              onUser={onUser}
              onChannel={onChannel}
              onSource={onForwardSource}
            />
          ) : null}
          {message.files?.length ? (
            <MessageFiles files={message.files} currentUserId={currentUserId} />
          ) : null}
          {message.edited ? (
            <span className="message-edited"> (edited)</span>
          ) : null}
        </div>
      )}
      {mode !== "edit" && (allowed || onForward || onMarkUnread || channelId)
        ? (() => {
            const menu = (
              <MessageMenu
                actions={actions}
                message={message}
                own={allowed}
                canPin={canPin}
                inConversation={Boolean(
                  conversation?.is_im || conversation?.is_mpim,
                )}
                disabled={locked}
                openerRef={opener}
                onEdit={allowed ? startEdit : undefined}
                onDelete={allowed ? () => setMode("delete") : undefined}
                onForward={onForward}
                onMarkUnread={onMarkUnread}
                replyNotifications={replyNotifications}
                extraItems={extraItems}
              />
            );
            return hoverActions !== undefined ? (
              <div
                className="message-actions"
                role="group"
                aria-label="Message actions"
              >
                {hoverActions}
                <ToolbarActions
                  actions={actions}
                  onForward={onForward}
                  disabled={locked}
                />
                {menu}
              </div>
            ) : (
              <div className="lifecycle-menu">{menu}</div>
            );
          })()
        : null}
      <MessageNotice actions={actions} />
      {mode === "delete" ? (
        <DeleteMessageDialog
          message={message}
          author={
            personName(users?.find((item) => item.id === message.user)) ||
            message.user
          }
          pending={state?.pending}
          locked={locked}
          users={users}
          channels={channels}
          currentUserId={currentUserId}
          onCancel={close}
          onDelete={() =>
            void onDelete().then((ok) => {
              if (ok) close();
            })
          }
        />
      ) : null}
      {confirmEmptyDelete ? (
        <dialog
          ref={deleteDialog}
          className="forward-dialog"
          aria-label="Delete message"
          onCancel={(event) => {
            event.preventDefault();
            if (!state?.pending) setConfirmEmptyDelete(false);
          }}
        >
          <h2>Delete message</h2>
          <p>Delete this message? This cannot be undone.</p>
          <RichMessage
            currentUserId={currentUserId}
            text={message.text}
            blocks={message.blocks}
            users={users}
            channels={channels}
          />
          {message.forward_snapshot ? (
            <ForwardQuote
              snapshot={message.forward_snapshot}
              users={users}
              channels={channels}
              currentUserId={currentUserId}
            />
          ) : null}
          <div className="forward-actions">
            <button
              type="button"
              autoFocus
              disabled={state?.pending}
              onClick={() => setConfirmEmptyDelete(false)}
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={locked}
              onClick={() =>
                void onDelete().then((ok) => {
                  if (ok) {
                    setConfirmEmptyDelete(false);
                    close();
                  }
                })
              }
            >
              Delete
            </button>
          </div>
        </dialog>
      ) : null}
      {state?.pending ? <p role="status">Saving…</p> : null}
      {state?.error ? (
        <p role="alert">
          {state.error}{" "}
          {state.unknown ? (
            <button onClick={() => window.location.reload()}>Reload</button>
          ) : null}
        </p>
      ) : null}
    </div>
  );
}

/** MS6: Slack's `Delete message` confirmation with a preview of the message. */
function DeleteMessageDialog({
  message,
  author,
  pending,
  locked,
  users,
  channels,
  currentUserId,
  onCancel,
  onDelete,
}: {
  message: LiveMessage;
  author: string;
  pending?: boolean;
  locked: boolean;
  users?: User[];
  channels?: Channel[];
  currentUserId?: string;
  onCancel(): void;
  onDelete(): void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  const time = formatClock(new Date(Number(message.ts.split(".")[0]) * 1000));
  return (
    <dialog
      ref={dialog}
      className="forward-dialog delete-message-dialog"
      aria-label="Delete message"
      onCancel={(event) => {
        event.preventDefault();
        if (!pending) onCancel();
      }}
      onKeyDown={(event) => {
        if (event.key === "Escape") event.stopPropagation();
      }}
    >
      <header>
        <h2>Delete message</h2>
        <button
          type="button"
          aria-label="Close"
          disabled={pending}
          onClick={onCancel}
        >
          ×
        </button>
      </header>
      <p>
        Are you sure you want to delete this message? This cannot be undone.
      </p>
      <div className="delete-message-preview">
        <div>
          <strong>{author}</strong> <time>{time}</time>
        </div>
        <RichMessage
          currentUserId={currentUserId}
          text={message.text}
          blocks={message.blocks}
          users={users}
          channels={channels}
        />
      </div>
      <div className="delete-message-actions">
        <button type="button" autoFocus disabled={pending} onClick={onCancel}>
          Cancel
        </button>
        <button
          type="button"
          className="is-danger"
          disabled={locked}
          onClick={onDelete}
        >
          Delete
        </button>
      </div>
    </dialog>
  );
}

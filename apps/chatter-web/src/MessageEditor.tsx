import { useEffect, useRef, useState } from "react";
import type { LiveMessage, User, Channel } from "./api";
import { RichEditor } from "./RichEditor";
import { RichMessage } from "./RichMessage";
import { hasRichContent, type RichBlocks } from "./rich-text";
import { Icon } from "./icons";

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
}: {
  message: LiveMessage;
  allowed: boolean;
  state?: MessageMutation;
  onEdit(text: string, blocks: RichBlocks | null): Promise<boolean>;
  onDelete(): Promise<boolean>;
  users?: User[];
  channels?: Channel[];
  currentUserId?: string;
  onUser?(id: string): void;
  onChannel?(id: string): void;
}) {
  const [mode, setMode] = useState<"view" | "menu" | "edit" | "delete">("view");
  const [text, setText] = useState(message.text);
  const [blocks, setBlocks] = useState<RichBlocks | null>(
    message.blocks ?? null,
  );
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
  const locked = Boolean(state?.pending || state?.unknown);
  return (
    <div
      className="message-lifecycle"
      onKeyDown={(event) => {
        if (event.key === "Escape" && mode !== "view") {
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
            if (!locked && hasRichContent(text, blocks))
              void onEdit(text, blocks).then((ok) => {
                if (ok) close();
              });
          }}
        >
          <RichEditor
            autoFocus
            variant="edit"
            label="Edit message"
            currentUserId={currentUserId}
            text={text}
            blocks={blocks}
            users={users}
            channels={channels}
            disabled={locked}
            onChange={(value, rich) => {
              setText(value);
              setBlocks(rich);
            }}
            onSend={() => {
              if (!locked && hasRichContent(text, blocks))
                void onEdit(text, blocks).then((ok) => {
                  if (ok) close();
                });
            }}
            actions={
              <>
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
                  disabled={locked || !hasRichContent(text, blocks)}
                >
                  Save
                </button>
              </>
            }
          />
        </form>
      ) : (
        <div className="message-text">
          <RichMessage
            currentUserId={currentUserId}
            text={message.text}
            blocks={message.blocks}
            users={users}
            channels={channels}
            onUser={onUser}
            onChannel={onChannel}
          />
          {message.edited ? (
            <span className="message-edited"> (edited)</span>
          ) : null}
        </div>
      )}
      {allowed && mode !== "edit" ? (
        <div className="lifecycle-menu">
          <button
            type="button"
            ref={opener}
            aria-label="More message actions"
            aria-expanded={mode === "menu"}
            disabled={locked}
            onClick={() => setMode(mode === "menu" ? "view" : "menu")}
          >
            <Icon name="more" />
          </button>
          {mode === "menu" ? (
            <div className="lifecycle-popup" role="menu">
              <button
                role="menuitem"
                onClick={() => {
                  setText(message.text);
                  setBlocks(message.blocks ?? null);
                  setMode("edit");
                }}
              >
                Edit message
              </button>
              <button role="menuitem" onClick={() => setMode("delete")}>
                Delete message
              </button>
            </div>
          ) : null}
        </div>
      ) : null}
      {mode === "delete" ? (
        <div
          className="lifecycle-confirm"
          role="alertdialog"
          aria-label="Delete message"
          aria-modal="false"
        >
          <p>
            Delete this message?{" "}
            {message.reply_count
              ? "Its thread and replies will remain visible."
              : "This cannot be undone."}
          </p>
          <button autoFocus disabled={state?.pending} onClick={close}>
            Cancel
          </button>{" "}
          <button
            disabled={locked}
            onClick={() =>
              void onDelete().then((ok) => {
                if (ok) close();
              })
            }
          >
            Delete
          </button>
        </div>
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

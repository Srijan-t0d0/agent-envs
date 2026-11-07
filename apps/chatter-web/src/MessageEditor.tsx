import { useEffect, useRef, useState } from "react";
import type { LiveMessage } from "./api";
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
}: {
  message: LiveMessage;
  allowed: boolean;
  state?: MessageMutation;
  onEdit(text: string): Promise<boolean>;
  onDelete(): Promise<boolean>;
}) {
  const [mode, setMode] = useState<"view" | "menu" | "edit" | "delete">("view");
  const [text, setText] = useState(message.text);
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
            if (!locked && text.trim())
              void onEdit(text).then((ok) => {
                if (ok) close();
              });
          }}
        >
          <textarea
            autoFocus
            aria-label="Edit message"
            value={text}
            disabled={locked}
            onChange={(event) => setText(event.target.value)}
          />
          <div>
            <button type="button" disabled={state?.pending} onClick={close}>
              Cancel
            </button>{" "}
            <button type="submit" disabled={locked || !text.trim()}>
              Save
            </button>
          </div>
        </form>
      ) : (
        <p className="message-text">
          {message.text}
          {message.edited ? " (edited)" : null}
        </p>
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

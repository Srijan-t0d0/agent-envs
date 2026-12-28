import { useEffect, useRef } from "react";

/** Asks before a scheduled message is sent right away. */
export function SendConfirmation({
  destination,
  busy,
  blocked,
  onClose,
  onSend,
  onRestoreFocus,
}: {
  destination: string;
  busy: boolean;
  blocked: boolean;
  onClose(): void;
  onRestoreFocus(): void;
  onSend(): void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => {
      if (element?.open) element.close();
      onRestoreFocus();
    };
  }, []);
  return (
    <dialog
      ref={dialog}
      className="draft-delete"
      aria-label="Send now?"
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) onClose();
      }}
    >
      <header>
        <h2>Send now?</h2>
        <button aria-label="Close" disabled={busy} onClick={onClose}>
          ×
        </button>
      </header>
      <p>Are you sure you want to send this message to {destination} now?</p>
      {blocked ? (
        <p role="alert">
          Send not available. Close and check the draft or Scheduled before
          trying again.
        </p>
      ) : null}
      <div className="draft-delete-actions">
        <button disabled={busy} onClick={onClose}>
          Send Later
        </button>
        <button disabled={busy} onClick={onClose}>
          Cancel
        </button>
        <button
          disabled={busy || blocked}
          className="schedule-primary"
          onClick={onSend}
        >
          Send Now
        </button>
      </div>
    </dialog>
  );
}

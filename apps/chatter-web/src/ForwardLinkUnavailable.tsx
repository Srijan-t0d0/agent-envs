import { useEffect, useRef } from "react";

/** Shown when a forwarded message or a message link cannot be opened. */
export function ForwardLinkUnavailable({
  onClose,
  onRestoreFocus,
  onRetry,
}: {
  onClose(): void;
  onRestoreFocus(): void;
  onRetry?(): void;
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
      className="forward-dialog"
      aria-labelledby="forward-link-error"
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <h2 id="forward-link-error">
        {onRetry
          ? "Could not read this link"
          : "We’re unable to open this link"}
      </h2>
      <p>
        {onRetry
          ? "The message has not been checked. Try reading it again."
          : "This link opens a message or conversation that you don’t have access to, or that’s been deleted."}
      </p>
      {onRetry ? (
        <button type="button" onClick={onRetry}>
          Retry
        </button>
      ) : null}
      <button type="button" autoFocus onClick={onClose}>
        Close
      </button>
    </dialog>
  );
}

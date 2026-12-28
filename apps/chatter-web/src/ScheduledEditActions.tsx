import type { RefObject } from "react";

/** Save changes and Message options, shown while a scheduled message is being edited. */
export function ScheduledEditActions({
  draftId,
  open,
  onOpenChange,
  trigger,
  saveDisabled,
  actionsDisabled,
  onSendNow,
  onSaveToDrafts,
}: {
  draftId: string;
  open: boolean;
  onOpenChange(open: boolean): void;
  trigger: RefObject<HTMLButtonElement | null>;
  saveDisabled: boolean;
  actionsDisabled: boolean;
  onSendNow(): void;
  onSaveToDrafts(): void;
}) {
  return (
    <>
      <button
        type="submit"
        className="schedule-primary"
        disabled={saveDisabled}
      >
        Save changes
      </button>
      <div className="edit-schedule-options">
        <button
          key={draftId}
          ref={trigger}
          type="button"
          aria-expanded={open}
          onClick={() => onOpenChange(!open)}
        >
          Message options
        </button>
        {open ? (
          <div className="edit-schedule-menu">
            <button
              type="button"
              disabled={actionsDisabled}
              onClick={() => {
                onOpenChange(false);
                onSendNow();
              }}
            >
              Send now
            </button>
            <button
              type="button"
              disabled={actionsDisabled}
              onClick={onSaveToDrafts}
            >
              Save to drafts
            </button>
          </div>
        ) : null}
      </div>
    </>
  );
}

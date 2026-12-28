import type { ComposeDraft, Workspace } from "./api";
import { RichEditor } from "./RichEditor";

/** The new message pane before it has a recipient: a hint and an editor that cannot send. */
export function NewMessageBlank({
  workspace,
  draft,
  onChange,
}: {
  workspace: Workspace;
  draft: ComposeDraft;
  onChange(change: Partial<ComposeDraft>): void;
}) {
  return (
    <div className="new-message-empty">
      <div className="new-message-empty-copy">
        <strong>Draft a message, without distractions</strong>
        <p>Select a recipient to start a message.</p>
      </div>
      <div className="composer-area">
        <div className="composer">
          <RichEditor
            currentUserId={workspace.userId}
            label="Message (select a recipient first)"
            placeholder="Start a new message"
            text={draft.text}
            blocks={draft.blocks}
            messageLink={draft.message_link}
            onRemoveLinkPreview={
              draft.message_link
                ? () =>
                    onChange({
                      message_link: {
                        ...draft.message_link!,
                        preview: null,
                        preview_enabled: false,
                      },
                    })
                : undefined
            }
            users={workspace.users}
            channels={workspace.channels}
            onChange={(text, blocks) => onChange({ text, blocks })}
            actions={
              draft.scheduled_id ? (
                <>
                  <button type="button" className="schedule-primary" disabled>
                    Save changes
                  </button>
                  <div className="edit-schedule-options">
                    <button type="button" disabled>
                      Message options
                    </button>
                  </div>
                </>
              ) : undefined
            }
          />
        </div>
      </div>
    </div>
  );
}

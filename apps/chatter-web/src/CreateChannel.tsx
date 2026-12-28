import { useEffect, useRef, useState } from "react";

type Props = {
  team: string;
  name: string;
  onName(name: string): void;
  isPrivate: boolean;
  onPrivacy(value: boolean): void;
  pending: boolean;
  unknown: boolean;
  error: string;
  onClose(): void;
  onCreate(): void;
  /** B1 (CH8): names already used, for the inline "already taken" error. */
  taken?: string[];
};

export function CreateChannel({
  team,
  name,
  onName,
  isPrivate,
  onPrivacy,
  pending,
  unknown,
  error,
  onClose,
  onCreate,
  taken = [],
}: Props) {
  const isTaken = taken.includes(name.trim());
  const dialog = useRef<HTMLDialogElement>(null);
  const [step, setStep] = useState(1);
  useEffect(() => {
    dialog.current?.showModal();
    dialog.current?.querySelector("input")?.focus();
  }, []);
  function close() {
    dialog.current?.close();
    onClose();
  }
  return (
    <dialog
      ref={dialog}
      className="create-channel-dialog"
      aria-labelledby="create-channel-title"
      onCancel={(event) => {
        event.preventDefault();
        close();
      }}
    >
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (step === 1) {
            if (name.trim() && !isTaken) setStep(2);
          } else if (!pending && !unknown) onCreate();
        }}
      >
        <header>
          <h2 id="create-channel-title">Create a channel</h2>
          <button type="button" aria-label="Close" onClick={close}>
            ×
          </button>
        </header>
        {step === 1 ? (
          <>
            <label htmlFor="create-channel-name">Name</label>
            <div className="create-name-input">
              <span aria-hidden="true">#</span>
              <input
                id="create-channel-name"
                aria-label="Channel name"
                aria-invalid={isTaken}
                aria-describedby={isTaken ? "create-channel-taken" : undefined}
                autoFocus
                placeholder="e.g. plan-budget"
                maxLength={80}
                value={name}
                // Slack normalises as you type: lowercase, spaces → "-".
                onChange={(event) =>
                  onName(event.target.value.toLowerCase().replace(/\s/g, "-"))
                }
              />
              <span>{80 - name.length}</span>
            </div>
            {isTaken ? (
              <p
                id="create-channel-taken"
                className="create-error"
                role="alert"
              >
                That name is already taken by a channel, username, or user group
                in {team}.
              </p>
            ) : null}
            <p className="create-help">
              Channels are where conversations happen around a topic. Use a name
              that is easy to find and understand.
            </p>
          </>
        ) : (
          <>
            <p className="create-channel-name"># {name}</p>
            <fieldset>
              <legend>Visibility</legend>
              <label>
                <input
                  autoFocus
                  type="radio"
                  name="visibility"
                  checked={!isPrivate}
                  onChange={() => onPrivacy(false)}
                />{" "}
                <span>
                  Public — anyone in <strong>{team}</strong>
                </span>
              </label>
              <label>
                <input
                  type="radio"
                  name="visibility"
                  checked={isPrivate}
                  onChange={() => onPrivacy(true)}
                />{" "}
                <span>
                  Private — only specific people
                  <small>Can only be viewed or joined by invitation</small>
                </span>
              </label>
            </fieldset>
          </>
        )}
        {error ? (
          <p role="alert">
            {error}{" "}
            {unknown ? (
              <button type="button" onClick={() => window.location.reload()}>
                Reload
              </button>
            ) : null}
          </p>
        ) : null}
        <footer>
          <span>Step {step} of 2</span>
          <div>
            {step === 2 ? (
              <button
                type="button"
                disabled={pending}
                onClick={() => setStep(1)}
              >
                Back
              </button>
            ) : null}
            <button
              className="create-primary"
              type="submit"
              disabled={
                step === 1 ? !name.trim() || isTaken : pending || unknown
              }
            >
              {step === 1 ? "Next" : pending ? "Creating…" : "Create"}
            </button>
          </div>
        </footer>
      </form>
    </dialog>
  );
}

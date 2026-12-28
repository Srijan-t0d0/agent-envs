import { useEffect, useRef, useState } from "react";
import { personName } from "./identity-display";
import { loadDetails, type BootstrapUser, type Channel } from "./api";

type Props = {
  channel: Channel;
  canReplace: boolean;
  users: BootstrapUser[];
  busy: boolean;
  error: string;
  unknown: boolean;
  onCancel(): void;
  onInvite(ids: string[]): void;
  onReplace(ids: string[]): void;
  /** B1 (CH1): opened right after Create; the footer offers "Skip for Now". */
  afterCreate?: boolean;
  /** Admins/owners get Slack's "Add all members of <workspace>" choice. */
  team?: string;
  isAdmin?: boolean;
  /** Fetch the channel's members and hide them (callers without a member list). */
  loadMembers?: boolean;
};

export function InvitePeople({
  channel,
  canReplace,
  users,
  busy,
  error,
  unknown,
  onCancel,
  onInvite,
  onReplace,
  afterCreate = false,
  team = "",
  isAdmin = false,
  loadMembers = false,
}: Props) {
  const [members, setMembers] = useState<string[]>([]);
  useEffect(() => {
    if (!loadMembers) return;
    const controller = new AbortController();
    loadDetails(channel.id, controller.signal).then(
      (d) => setMembers(d.members),
      () => {},
    );
    return () => controller.abort();
  }, [channel.id, loadMembers]);
  users = users.filter((user) => !members.includes(user.id));
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const continueButton = useRef<HTMLButtonElement>(null);
  const [warning, setWarning] = useState(channel.is_private && !afterCreate);
  const [skipping, setSkipping] = useState(false);
  const [everyone, setEveryone] = useState(isAdmin && afterCreate);
  const [replacement, setReplacement] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const backButton = useRef<HTMLButtonElement>(null);
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<BootstrapUser[]>([]);
  const [active, setActive] = useState(0);
  const matches = users.filter(
    (user) =>
      !selected.some((item) => item.id === user.id) &&
      `${user.display_name} ${user.real_name} ${user.name}`
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );
  const locked = busy || unknown;
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  useEffect(() => {
    if (warning) continueButton.current?.focus();
    else if (confirming) backButton.current?.focus();
    else if (skipping) backButton.current?.focus();
    else input.current?.focus();
  }, [warning, confirming, skipping]);
  function cancel() {
    dialog.current?.close();
    onCancel();
  }
  function select(user: BootstrapUser) {
    if (locked || selected.length >= 1000) return;
    setSelected([...selected, user]);
    setQuery("");
    setActive(0);
    input.current?.focus();
  }
  return (
    <dialog
      ref={dialog}
      className={
        warning || confirming ? "invite-dialog invite-warning" : "invite-dialog"
      }
      role={warning || confirming ? "alertdialog" : undefined}
      aria-labelledby="invite-title"
      aria-describedby={warning ? "invite-warning-description" : undefined}
      onCancel={(event) => {
        event.preventDefault();
        event.stopPropagation();
        if (busy) return;
        // Slack: closing with nobody picked asks "Skip without inviting?".
        if (
          !warning &&
          !confirming &&
          !skipping &&
          !selected.length &&
          !everyone
        )
          setSkipping(true);
        else cancel();
      }}
    >
      {warning ? (
        <>
          <header>
            <h2 id="invite-title">
              Anyone you add will be able to see all of the channel’s contents
            </h2>
            <button
              type="button"
              aria-label="Close add people"
              onClick={cancel}
            >
              ×
            </button>
          </header>
          <p id="invite-warning-description">
            New members will be able to see all history in #{channel.name}.
          </p>
          <div className="invite-warning-choice">
            <label>
              <input
                type="radio"
                name="invite-choice"
                checked={!replacement}
                onChange={() => setReplacement(false)}
              />{" "}
              <strong>Add to {channel.name}</strong>
              <p>Add new members to the existing channel</p>
            </label>
            <label>
              <input
                type="radio"
                name="invite-choice"
                checked={replacement}
                disabled={!canReplace}
                onChange={() => setReplacement(true)}
              />{" "}
              <strong>Create a new channel</strong>
              <p>
                Archive the existing channel and add its members to a new
                channel with no history.{" "}
                {!canReplace && "Only the channel creator can do this."}
              </p>
            </label>
          </div>
          <footer>
            <button type="button" onClick={cancel}>
              Cancel
            </button>
            <button
              ref={continueButton}
              type="button"
              className="invite-add"
              onClick={() => setWarning(false)}
            >
              Continue
            </button>
          </footer>
        </>
      ) : skipping ? (
        <>
          <header>
            <h2 id="invite-title">Skip without inviting?</h2>
          </header>
          <p>
            You can add members later, but channels are best with at least a few
            teammates together.
          </p>
          <footer>
            <button
              ref={backButton}
              type="button"
              onClick={() => setSkipping(false)}
            >
              Back
            </button>
            <button type="button" className="invite-add" onClick={cancel}>
              Skip for Now
            </button>
          </footer>
        </>
      ) : confirming ? (
        <>
          <header>
            <h2 id="invite-title">Create a new channel?</h2>
          </header>
          <p>
            #{channel.name} will be archived and renamed. A new private channel
            named #{channel.name} will include the current members and selected
            people. Its history will be empty; the old history remains in the
            archived channel.
          </p>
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
            <button
              ref={backButton}
              type="button"
              disabled={locked}
              onClick={() => setConfirming(false)}
            >
              Back
            </button>
            <button type="button" disabled={busy} onClick={cancel}>
              Cancel
            </button>
            <button
              type="button"
              className="invite-add"
              disabled={locked}
              onClick={() => onReplace(selected.map((user) => user.id))}
            >
              {busy ? "Creating…" : "Create and archive"}
            </button>
          </footer>
        </>
      ) : (
        <>
          <header>
            <div>
              <h2 id="invite-title">Add people to channel</h2>
              <small>
                Add people to {channel.is_private ? "🔒" : "#"}
                {channel.name}
              </small>
            </div>
            <button
              type="button"
              aria-label="Close"
              disabled={busy}
              onClick={() =>
                !selected.length && !everyone ? setSkipping(true) : cancel()
              }
            >
              ×
            </button>
          </header>
          <div className="invite-body">
            {isAdmin ? (
              <div
                className="invite-scope"
                role="radiogroup"
                aria-label="Who to add"
              >
                <label>
                  <input
                    type="radio"
                    name="invite-scope"
                    checked={everyone}
                    disabled={locked}
                    onChange={() => setEveryone(true)}
                  />{" "}
                  Add all members of {team}
                </label>
                <label>
                  <input
                    type="radio"
                    name="invite-scope"
                    checked={!everyone}
                    disabled={locked}
                    onChange={() => setEveryone(false)}
                  />{" "}
                  Add specific people
                </label>
              </div>
            ) : (
              <p className="invite-label">Add specific people</p>
            )}
            {everyone ? null : (
              <>
                <div className="invite-input">
                  {selected.map((user) => (
                    <span className="invite-chip" key={user.id}>
                      {personName(user as never)}
                      <button
                        type="button"
                        disabled={locked}
                        aria-label={`Remove ${personName(user as never)}`}
                        onClick={() => {
                          setSelected(
                            selected.filter((item) => item.id !== user.id),
                          );
                          input.current?.focus();
                        }}
                      >
                        ×
                      </button>
                    </span>
                  ))}
                  <input
                    ref={input}
                    role="combobox"
                    aria-label="Coworkers"
                    aria-expanded="true"
                    aria-controls="invite-suggestions"
                    aria-activedescendant={
                      matches[active]
                        ? `invite-${matches[active].id}`
                        : undefined
                    }
                    autoComplete="off"
                    placeholder={selected.length ? "" : "Enter a name or email"}
                    value={query}
                    disabled={locked}
                    onChange={(event) => {
                      setQuery(event.target.value);
                      setActive(0);
                    }}
                    onKeyDown={(event) => {
                      if (event.key === "ArrowDown" && matches.length) {
                        event.preventDefault();
                        setActive((active + 1) % matches.length);
                      } else if (event.key === "ArrowUp" && matches.length) {
                        event.preventDefault();
                        setActive(
                          (active - 1 + matches.length) % matches.length,
                        );
                      } else if (event.key === "Enter") {
                        event.preventDefault();
                        if (matches[active]) select(matches[active]);
                      } else if (
                        event.key === "Backspace" &&
                        !query &&
                        selected.length
                      )
                        setSelected(selected.slice(0, -1));
                    }}
                  />
                </div>
                <p className="invite-label">
                  {query ? "Search results" : "Suggestions"}
                </p>
                <div
                  id="invite-suggestions"
                  role="listbox"
                  aria-label="Suggestions"
                  className="invite-suggestions"
                >
                  {matches.map((user, index) => (
                    <div
                      id={`invite-${user.id}`}
                      role="option"
                      aria-selected={index === active}
                      className={
                        index === active
                          ? "invite-option active"
                          : "invite-option"
                      }
                      key={user.id}
                      onMouseDown={(event) => event.preventDefault()}
                      onClick={() => select(user)}
                    >
                      <span className="invite-avatar" aria-hidden="true">
                        {personName(user as never)
                          ?.slice(0, 1)
                          .toUpperCase()}
                      </span>
                      <span>{personName(user as never)}</span>
                      <span className="invite-plus" aria-hidden="true">
                        +
                      </span>
                    </div>
                  ))}
                </div>
                {!matches.length ? (
                  <p role="status" className="invite-empty">
                    No people found.
                  </p>
                ) : null}
              </>
            )}
            {error ? (
              <p role="alert">
                {error}{" "}
                {unknown ? (
                  <button
                    type="button"
                    onClick={() => window.location.reload()}
                  >
                    Reload
                  </button>
                ) : null}
              </p>
            ) : null}
            <footer>
              {channel.is_private ? (
                <button
                  type="button"
                  disabled={locked}
                  onClick={() => setWarning(true)}
                >
                  Back
                </button>
              ) : null}
              {afterCreate && !everyone && !selected.length ? (
                <button type="button" className="invite-add" onClick={cancel}>
                  Skip for Now
                </button>
              ) : (
                <button
                  type="button"
                  className="invite-add"
                  disabled={
                    locked || (everyone ? !users.length : !selected.length)
                  }
                  onClick={() =>
                    replacement
                      ? setConfirming(true)
                      : onInvite(
                          everyone
                            ? users.map((user) => user.id)
                            : selected.map((user) => user.id),
                        )
                  }
                >
                  {busy ? "Adding…" : "Done"}
                </button>
              )}
            </footer>
          </div>
        </>
      )}
    </dialog>
  );
}

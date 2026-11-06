import { useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { Reaction } from "./api";
import { Icon } from "./icons";

const glyphs: Record<string, string> = {
  eyes: "👀",
  heart: "❤️",
  joy: "😂",
  pray: "🙏",
  raised_hands: "🙌",
  rocket: "🚀",
  tada: "🎉",
  thumbsup: "👍",
  wave: "👋",
  white_check_mark: "✅",
};
export type ReactionControls = {
  reactions: Reaction[];
  names: string[];
  userId: string;
  disabled: boolean;
  pending: boolean;
  error?: string;
  recover?: boolean;
  onToggle(name: string, owned: boolean): void;
  onRefresh(): void;
};

export function ReactionChips(props: ReactionControls) {
  return (
    <>
      {props.reactions.length ? (
        <div className="reaction-chips">
          {props.reactions.map((reaction) => {
            const owned = reaction.users.includes(props.userId);
            return (
              <button
                key={reaction.name}
                className="reaction-chip"
                aria-label={`:${reaction.name}: ${reaction.count}`}
                aria-pressed={owned}
                disabled={props.disabled || props.pending || props.recover}
                onClick={() => props.onToggle(reaction.name, owned)}
              >
                <span aria-hidden="true">
                  {glyphs[reaction.name] ?? `:${reaction.name}:`}
                </span>{" "}
                {reaction.count}
              </button>
            );
          })}
        </div>
      ) : null}
      {props.pending ? (
        <span className="reaction-status" role="status">
          Updating reaction…
        </span>
      ) : null}
      {props.error ? (
        <div className="reaction-error" role="alert">
          {props.error}{" "}
          {props.recover ? (
            <button onClick={props.onRefresh}>Refresh reaction</button>
          ) : null}
        </div>
      ) : null}
    </>
  );
}

export function ReactionPicker(props: ReactionControls) {
  const searchId = useId();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [position, setPosition] = useState({ left: 8, top: 8 });
  const button = useRef<HTMLButtonElement>(null);
  const popup = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  function close(restore: boolean) {
    setOpen(false);
    if (restore) button.current?.focus();
  }
  useEffect(() => {
    if (!open) return;
    input.current?.focus();
    function outside(event: PointerEvent) {
      if (
        !popup.current?.contains(event.target as Node) &&
        !button.current?.contains(event.target as Node)
      )
        close(false);
    }
    function key(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        close(true);
      }
    }
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", key, true);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("keydown", key, true);
    };
  }, [open]);
  function show() {
    const rect = button.current!.getBoundingClientRect();
    const width = Math.min(361, window.innerWidth - 16);
    const height = Math.min(468, window.innerHeight - 16);
    setPosition({
      left: Math.max(
        8,
        Math.min(rect.right - width, window.innerWidth - width - 8),
      ),
      top: Math.max(
        8,
        Math.min(rect.top - height, window.innerHeight - height - 8),
      ),
    });
    setQuery("");
    setOpen(true);
  }
  return (
    <>
      <button
        ref={button}
        aria-label="Add reaction"
        aria-expanded={open}
        aria-haspopup="dialog"
        disabled={props.disabled || props.pending || props.recover}
        onClick={() => (open ? close(true) : show())}
      >
        <Icon name="emoji" />
      </button>
      {open
        ? createPortal(
            <div
              ref={popup}
              className="reaction-picker"
              role="dialog"
              aria-label="Choose a reaction"
              style={position}
            >
              <label htmlFor={searchId}>Search emoji</label>
              <input
                ref={input}
                id={searchId}
                placeholder="Search emoji"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
              />
              <p>Workspace emoji</p>
              <div className="reaction-picker-grid">
                {props.names
                  .filter((name) => name.includes(query.toLowerCase()))
                  .map((name) => (
                    <button
                      key={name}
                      aria-label={`:${name}:`}
                      title={`:${name}:`}
                      onClick={() => {
                        const owned = props.reactions.some(
                          (reaction) =>
                            reaction.name === name &&
                            reaction.users.includes(props.userId),
                        );
                        close(true);
                        props.onToggle(name, owned);
                      }}
                    >
                      {glyphs[name] ?? `:${name}:`}
                    </button>
                  ))}
              </div>
            </div>,
            document.body,
          )
        : null}
    </>
  );
}

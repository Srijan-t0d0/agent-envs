// Parity batch 4: conversation star toggle and per-conversation notification
// menu, shared by the channel header, its "More channel actions" menu and the
// Details dialog. Changes are broadcast on window as
// "chatter:channel-prefs-changed" (detail: ChannelPrefs) so other surfaces
// (the sidebar) can update without a reload.
import {
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import {
  loadChannelPrefs,
  saveChannelPrefs,
  setChannelStarred,
  type Channel,
  type ChannelNotificationLevel,
  type ChannelPrefs,
} from "./api";
import { Icon } from "./icons";

export const CHANNEL_PREFS_EVENT = "chatter:channel-prefs-changed";

export function useChannelPrefs(channel: string) {
  const [prefs, setPrefs] = useState<ChannelPrefs>();
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    setPrefs(undefined);
    loadChannelPrefs(channel, controller.signal).then(setPrefs, () => {});
    const onChange = (event: Event) => {
      const detail = (event as CustomEvent<ChannelPrefs>).detail;
      if (detail?.channel === channel) setPrefs(detail);
    };
    window.addEventListener(CHANNEL_PREFS_EVENT, onChange);
    return () => {
      controller.abort();
      window.removeEventListener(CHANNEL_PREFS_EVENT, onChange);
    };
  }, [channel]);
  function publish(next: ChannelPrefs) {
    setPrefs(next);
    window.dispatchEvent(
      new CustomEvent(CHANNEL_PREFS_EVENT, { detail: next }),
    );
  }
  async function run(action: () => Promise<ChannelPrefs>) {
    setError("");
    try {
      publish(await action());
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save.");
    }
  }
  return {
    prefs,
    error,
    toggleStar: () =>
      run(async () => {
        await setChannelStarred(channel, !prefs?.starred);
        return loadChannelPrefs(channel);
      }),
    setNotifications: (choice: NotificationChoice) =>
      run(() =>
        saveChannelPrefs(
          channel,
          choice === "mute"
            ? { muted: true }
            : { notifications: choice, muted: false },
        ),
      ),
    // B1 (CH4/CH5): direct mute toggle, "Temporarily mute…", Advanced settings.
    setMuted: (muted: boolean) =>
      run(() => saveChannelPrefs(channel, { muted })),
    muteFor: (period: "1h" | "tomorrow") =>
      run(() => saveChannelPrefs(channel, { mute_for: period })),
    setFlag: (key: AdvancedFlag, value: boolean) =>
      run(() => saveChannelPrefs(channel, { [key]: value })),
  };
}
export type ChannelPrefsControl = ReturnType<typeof useChannelPrefs>;

type NotificationChoice = "all" | "mentions" | "mute";
type AdvancedFlag = "desktop" | "mobile" | "badge_all" | "follow_threads";
const CHOICES: [NotificationChoice, string, string][] = [
  ["all", "All new posts", "Messages and threads you follow"],
  ["mentions", "Just mentions", "@you, @channel, @here"],
  [
    "mute",
    "Mute and hide",
    "Only badge the channel when someone @mentions you",
  ],
];
export function notificationChoice(
  prefs: ChannelPrefs | undefined,
  fallback: ChannelNotificationLevel,
): NotificationChoice {
  if (prefs?.muted || prefs?.muted_until) return "mute";
  const level =
    !prefs || prefs.notifications === "default"
      ? fallback
      : prefs.notifications;
  return level === "all" ? "all" : "mentions";
}

export function StarToggle({
  channel,
  control,
  className = "",
}: {
  channel: Channel;
  control: ChannelPrefsControl;
  className?: string;
}) {
  const noun = channel.is_im || channel.is_mpim ? "conversation" : "channel";
  const starred = Boolean(control.prefs?.starred);
  return (
    <button
      type="button"
      className={`star-toggle ${starred ? "is-starred" : ""} ${className}`}
      aria-pressed={starred}
      aria-label={starred ? `Unstar ${noun}` : `Star ${noun}`}
      title={starred ? `Unstar ${noun}` : `Star ${noun}`}
      disabled={!control.prefs}
      onClick={() => void control.toggleStar()}
    >
      <Icon name="star" />
    </button>
  );
}

/** Close a popup on outside click or Escape, returning focus to its opener. */
export function usePopup() {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const opener = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    const onDown = (event: MouseEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open]);
  function close() {
    setOpen(false);
    opener.current?.focus();
  }
  function onKeyDown(event: KeyboardEvent) {
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      close();
      return;
    }
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    const items = [
      ...(root.current?.querySelectorAll<HTMLElement>(
        "[role=menu] > [role^=menuitem]:not([disabled]), [role=menu] > li > [role^=menuitem]:not([disabled]), [role=menu] > .channel-submenu > [role^=menuitem]:not([disabled])",
      ) ?? []),
    ];
    if (!items.length) return;
    event.preventDefault();
    const index = items.indexOf(document.activeElement as HTMLElement);
    const next =
      event.key === "ArrowDown"
        ? (index + 1) % items.length
        : (index - 1 + items.length) % items.length;
    items[next].focus();
  }
  return { open, setOpen, root, opener, close, onKeyDown };
}

export function NotificationsMenu({
  control,
  fallback,
  variant,
}: {
  channel: Channel;
  control: ChannelPrefsControl;
  fallback: ChannelNotificationLevel;
  variant: "bell" | "dropdown";
}) {
  const popup = usePopup();
  const more = usePopup();
  const [advanced, setAdvanced] = useState(false);
  const current = notificationChoice(control.prefs, fallback);
  const label = CHOICES.find(([key]) => key === current)?.[1] ?? "";
  useEffect(() => {
    if (popup.open)
      popup.root.current
        ?.querySelector<HTMLElement>("[role=menuitemradio][aria-checked=true]")
        ?.focus();
  }, [popup.open]);
  return (
    <>
      <div
        className="channel-popup"
        ref={popup.root}
        onKeyDown={popup.onKeyDown}
      >
        <button
          ref={popup.opener}
          type="button"
          className={
            variant === "bell" ? "header-icon-button" : "details-notifications"
          }
          aria-label={
            variant === "bell"
              ? `Edit notifications (${label})`
              : `Notifications: ${label}`
          }
          title={variant === "bell" ? "Edit notifications" : undefined}
          aria-haspopup="menu"
          aria-expanded={popup.open}
          disabled={!control.prefs}
          onClick={() => popup.setOpen(!popup.open)}
        >
          <Icon name="bell" />
          {variant === "dropdown" ? (
            <>
              {" "}
              {label} <Icon name="chevron" />
            </>
          ) : null}
        </button>
        {popup.open ? (
          <div className="channel-popup-menu">
            <p className="channel-popup-heading">Notify you about…</p>
            <div role="menu" aria-label="Edit notifications">
              {CHOICES.map(([key, text, hint]) => (
                <button
                  key={key}
                  type="button"
                  role="menuitemradio"
                  aria-checked={current === key}
                  aria-label={text}
                  onClick={() => {
                    popup.close();
                    void control.setNotifications(key);
                  }}
                >
                  <span className="radio-dot" aria-hidden="true">
                    {current === key ? "●" : "○"}
                  </span>
                  {text}
                  <small className="channel-popup-hint">{hint}</small>
                </button>
              ))}
              <hr />
              <div className="channel-submenu" ref={more.root}>
                <button
                  type="button"
                  role="menuitem"
                  aria-haspopup="menu"
                  aria-expanded={more.open}
                  onClick={() => more.setOpen(!more.open)}
                  onKeyDown={(event) => {
                    if (event.key === "ArrowRight") {
                      event.preventDefault();
                      more.setOpen(true);
                      setTimeout(() =>
                        more.root.current
                          ?.querySelector<HTMLElement>(
                            "[role=menu] [role^=menuitem]",
                          )
                          ?.focus(),
                      );
                    }
                  }}
                >
                  More options <span aria-hidden="true">▸</span>
                </button>
                {more.open ? (
                  <div
                    className="channel-popup-menu is-sub"
                    role="menu"
                    aria-label="More options"
                    onKeyDown={(event) => {
                      if (event.key === "ArrowLeft" || event.key === "Escape") {
                        event.preventDefault();
                        event.stopPropagation();
                        more.close();
                      }
                    }}
                  >
                    <p className="channel-popup-heading">Temporarily mute…</p>
                    {(
                      [
                        ["tomorrow", "Until tomorrow"],
                        ["1h", "1 hour"],
                      ] as const
                    ).map(([period, text]) => (
                      <button
                        key={period}
                        type="button"
                        role="menuitemradio"
                        aria-checked={false}
                        onClick={() => {
                          more.setOpen(false);
                          popup.close();
                          void control.muteFor(period);
                        }}
                      >
                        {text}
                      </button>
                    ))}
                    <hr />
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        more.setOpen(false);
                        popup.close();
                        window.dispatchEvent(
                          new CustomEvent("chatter:open-preferences", {
                            detail: "notifications",
                          }),
                        );
                      }}
                    >
                      Edit default preferences
                    </button>
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        more.setOpen(false);
                        popup.setOpen(false);
                        setAdvanced(true);
                      }}
                    >
                      Advanced settings
                    </button>
                  </div>
                ) : null}
              </div>
            </div>
          </div>
        ) : null}
        {control.error ? (
          <span role="alert" className="sr-only">
            {control.error}
          </span>
        ) : null}
      </div>
      {advanced ? (
        <AdvancedSettings
          control={control}
          label={label}
          onClose={() => {
            setAdvanced(false);
            popup.opener.current?.focus();
          }}
        />
      ) : null}
    </>
  );
}

export function MenuItem({
  children,
  onSelect,
  disabled = false,
  label,
}: {
  children: ReactNode;
  onSelect?(): void;
  disabled?: boolean;
  label?: string;
}) {
  return (
    <button
      type="button"
      role="menuitem"
      disabled={disabled || !onSelect}
      aria-label={
        disabled || !onSelect
          ? `${label ?? String(children)} (not available)`
          : label
      }
      onClick={onSelect}
    >
      {children}
    </button>
  );
}

export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

/** B1 (CH4): the bell's More options › Advanced settings dialog (changes apply live). */
function AdvancedSettings({
  control,
  label,
  onClose,
}: {
  control: ChannelPrefsControl;
  label: string;
  onClose(): void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  const prefs = control.prefs;
  const rows: [AdvancedFlag, string, string, string][] = [
    [
      "desktop",
      "Desktop notifications",
      "You'll see a banner when new messages come in.",
      "Get push notifications on desktop",
    ],
    ["mobile", "Mobile notifications", "", "Get push notifications on mobile"],
    [
      "badge_all",
      "",
      "Show a badge (1) on the channel name for every new message.",
      "Badge every new message in your sidebar",
    ],
    [
      "follow_threads",
      "",
      "Get notified about every new thread and its replies.",
      "Follow every thread",
    ],
  ];
  return (
    <dialog
      ref={ref}
      className="channel-advanced-dialog"
      aria-labelledby="channel-advanced-title"
      onCancel={(event) => {
        event.preventDefault();
        event.stopPropagation();
        onClose();
      }}
    >
      <header>
        <div>
          <h2 id="channel-advanced-title">Advanced settings</h2>
          <small>Notifications set to {label.toLowerCase()}</small>
        </div>
        <button type="button" aria-label="Close" onClick={onClose}>
          ×
        </button>
      </header>
      {rows.map(([key, heading, hint, text]) => (
        <div className="channel-advanced-row" key={key}>
          {heading ? <strong>{heading}</strong> : null}
          <label>
            <span>{text}</span>
            <input
              type="checkbox"
              role="switch"
              checked={Boolean(prefs?.[key])}
              disabled={!prefs}
              onChange={(event) =>
                void control.setFlag(key, event.target.checked)
              }
            />
          </label>
          {hint ? <small>{hint}</small> : null}
        </div>
      ))}
      {control.error ? <p role="alert">{control.error}</p> : null}
      <footer>
        <button type="button" autoFocus onClick={onClose}>
          Close
        </button>
      </footer>
    </dialog>
  );
}

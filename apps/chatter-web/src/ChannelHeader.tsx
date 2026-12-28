// Parity batch 4: the conversation header (star, name, topic, pins, members,
// notifications, in-channel search, "More channel actions") and the tab row
// with its "+" (Add a tab) menu.
import { useEffect, useState, type ReactNode } from "react";
import {
  conversationLink,
  loadDetails,
  loadPins,
  type Channel,
  type ChannelNotificationLevel,
  type PinEntry,
  type User,
} from "./api";
import {
  MenuItem,
  NotificationsMenu,
  StarToggle,
  copyText,
  useChannelPrefs,
  usePopup,
} from "./ChannelPrefs";
import { Icon, Unavailable } from "./icons";

export type DetailsTab = "about" | "members" | "settings" | "tabs";

/** Fill the global search box with an in: modifier and focus it (Slack's "Search in channel"). */
export function searchIn(
  channel: Channel,
  users: User[],
  currentUserId: string,
) {
  let scope = `#${channel.name}`;
  if (channel.is_im) {
    const other =
      (channel.members ?? []).find((id) => id !== currentUserId) ??
      currentUserId;
    scope = `@${users.find((user) => user.id === other)?.name ?? other}`;
  } else if (channel.is_mpim) scope = channel.id;
  const input = document.querySelector<HTMLInputElement>(".search-box input");
  if (!input) return;
  const setter = Object.getOwnPropertyDescriptor(
    HTMLInputElement.prototype,
    "value",
  )?.set;
  setter?.call(input, `in:${scope} `);
  input.dispatchEvent(new Event("input", { bubbles: true }));
  input.focus();
  input.setSelectionRange(input.value.length, input.value.length);
}

export function ChannelHeader({
  channel,
  users,
  currentUserId,
  notificationDefault = "mentions",
  onDetails,
  onDetailsTab,
  onOpenMessage,
  onManage,
  onViewProfile,
}: {
  channel: Channel;
  users: User[];
  currentUserId: string;
  notificationDefault?: ChannelNotificationLevel;
  onDetails(members: boolean): void;
  onDetailsTab?(tab: DetailsTab): void;
  onOpenMessage?(thread: string | undefined, ts: string): void;
  onManage?(method: string, args: Record<string, unknown>): Promise<boolean>;
  onViewProfile?(user: string): void;
}) {
  const isDm = Boolean(channel.is_im || channel.is_mpim);
  const prefs = useChannelPrefs(channel.id);
  const actions = usePopup();
  const copy = usePopup();
  const detailsSub = usePopup();
  const addTab = usePopup();
  const isIm = Boolean(channel.is_im);
  const otherId =
    (channel.members ?? []).find((id) => id !== currentUserId) ?? currentUserId;
  // B1 (CH13): one member count everywhere — people only, like the Members tab.
  const [memberCount, setMemberCount] = useState<number>();
  useEffect(() => {
    if (isDm) return;
    const controller = new AbortController();
    setMemberCount(undefined);
    loadDetails(channel.id, controller.signal)
      .then((d) =>
        setMemberCount(
          d.members.filter((id) => !users.find((u) => u.id === id)?.is_bot)
            .length,
        ),
      )
      .catch(() => {});
    return () => controller.abort();
  }, [channel.id, channel.num_members, isDm, users]);
  const shownCount = memberCount ?? channel.num_members;
  // B1 (CH14): the Pins tab appears once something is pinned.
  const [pins, setPins] = useState<PinEntry[]>([]);
  const [pinsOpen, setPinsOpen] = useState(false);
  const [pinsRefresh, setPinsRefresh] = useState(0);
  useEffect(() => {
    const onChange = (event: Event) => {
      if ((event as CustomEvent<string>).detail === channel.id)
        setPinsRefresh((n) => n + 1);
    };
    window.addEventListener("chatter:pins", onChange);
    return () => window.removeEventListener("chatter:pins", onChange);
  }, [channel.id]);
  useEffect(() => {
    if (!channel.is_member && channel.is_private) return;
    const controller = new AbortController();
    loadPins(channel.id, controller.signal).then(setPins, () => setPins([]));
    return () => controller.abort();
  }, [channel.id, channel.is_member, channel.is_private, pinsRefresh]);
  useEffect(() => setPinsOpen(false), [channel.id]);
  const [status, setStatus] = useState("");
  const openTab = (tab: DetailsTab) =>
    onDetailsTab ? onDetailsTab(tab) : onDetails(tab === "members");
  async function copyAndClose(text: Promise<string> | string, what: string) {
    actions.close();
    const ok = await copyText(await text);
    setStatus(
      ok
        ? `${what} copied to clipboard`
        : `Could not copy ${what.toLowerCase()}`,
    );
    setTimeout(() => setStatus(""), 3000);
  }
  const noun = isDm ? "conversation" : "channel";
  return (
    <>
      <header className="channel-header">
        <StarToggle channel={channel} control={prefs} />
        <h1>
          <button
            className="channel-title-button"
            onClick={() => onDetails(false)}
            aria-label={`Details for ${channel.name}`}
          >
            {!isDm ? (
              <Icon name={channel.is_private ? "lock" : "hash"} />
            ) : null}
            {channel.name}
          </button>
        </h1>
        {channel.topic?.value ? (
          <p className="channel-topic">{channel.topic.value}</p>
        ) : null}
        {prefs.prefs?.muted || prefs.prefs?.muted_until ? (
          <span className="channel-muted-badge">Muted</span>
        ) : null}
        <div className="channel-header-tools">
          {!isIm ? (
            <button
              className="member-count"
              aria-label={`View ${shownCount === 1 ? "" : "all "}${shownCount} member${shownCount === 1 ? "" : "s"}.${channel.is_member ? " Includes you." : ""}`}
              onClick={() => onDetails(true)}
            >
              <Icon name="people" />
              {shownCount}
            </button>
          ) : null}
          <Unavailable name="Huddle">
            <Icon name="headphones" />
            <span>Huddle</span>
          </Unavailable>
          {isIm ? (
            // B1 (CH5): 1:1 DMs get a direct mute toggle, not the 3-radio menu.
            <button
              type="button"
              className="header-icon-button"
              aria-label="Mute conversation"
              title={
                prefs.prefs?.muted ? "Unmute conversation" : "Mute conversation"
              }
              aria-pressed={Boolean(prefs.prefs?.muted)}
              disabled={!prefs.prefs}
              onClick={() => void prefs.setMuted(!prefs.prefs?.muted)}
            >
              <Icon name="bell" />
            </button>
          ) : (
            <NotificationsMenu
              channel={channel}
              control={prefs}
              fallback={notificationDefault}
              variant="bell"
            />
          )}
          <button
            type="button"
            className="header-icon-button"
            aria-label={`Search in ${isDm ? "conversation" : `#${channel.name}`}`}
            title="Search in channel"
            onClick={() => searchIn(channel, users, currentUserId)}
          >
            <Icon name="search" />
          </button>
          <div
            className="channel-popup"
            ref={actions.root}
            onKeyDown={actions.onKeyDown}
          >
            <button
              ref={actions.opener}
              type="button"
              className="header-icon-button"
              aria-label={`More ${noun} actions`}
              title={`More ${noun} actions`}
              aria-haspopup="menu"
              aria-expanded={actions.open}
              onClick={() => {
                actions.setOpen(!actions.open);
                copy.setOpen(false);
              }}
            >
              <Icon name="more" />
            </button>
            {actions.open ? (
              <div
                className="channel-popup-menu is-right"
                role="menu"
                aria-label={`More ${noun} actions`}
              >
                <Submenu
                  label={isDm ? "Conversation details" : "Channel details"}
                  popup={detailsSub}
                  onOpen={() => copy.setOpen(false)}
                >
                  <MenuItem
                    onSelect={() => {
                      actions.close();
                      onDetails(false);
                    }}
                  >
                    {isDm
                      ? "Open conversation details"
                      : "Open channel details"}
                  </MenuItem>
                  <MenuItem
                    onSelect={() => {
                      actions.close();
                      searchIn(channel, users, currentUserId);
                    }}
                  >
                    {isDm ? "Search in conversation" : "Search in channel"}
                  </MenuItem>
                </Submenu>
                {isIm && onViewProfile ? (
                  <MenuItem
                    onSelect={() => {
                      actions.close();
                      onViewProfile(otherId);
                    }}
                  >
                    View full profile
                  </MenuItem>
                ) : null}
                <div className="channel-submenu" ref={copy.root}>
                  <button
                    type="button"
                    role="menuitem"
                    aria-haspopup="menu"
                    aria-expanded={copy.open}
                    onClick={() => {
                      copy.setOpen(!copy.open);
                      detailsSub.setOpen(false);
                    }}
                    onKeyDown={(event) => {
                      if (event.key === "ArrowRight") {
                        event.preventDefault();
                        copy.setOpen(true);
                        setTimeout(() =>
                          copy.root.current
                            ?.querySelector<HTMLElement>(
                              "[role=menu] [role=menuitem]",
                            )
                            ?.focus(),
                        );
                      }
                    }}
                  >
                    Copy <span aria-hidden="true">▸</span>
                  </button>
                  {copy.open ? (
                    <div
                      className="channel-popup-menu is-sub"
                      role="menu"
                      aria-label="Copy"
                      onKeyDown={(event) => {
                        if (
                          event.key === "ArrowLeft" ||
                          event.key === "Escape"
                        ) {
                          event.preventDefault();
                          event.stopPropagation();
                          copy.close();
                        }
                      }}
                    >
                      <MenuItem
                        onSelect={() =>
                          void copyAndClose(
                            conversationLink(channel.id),
                            "Link",
                          )
                        }
                      >
                        Copy link
                      </MenuItem>
                      {!isDm ? (
                        <MenuItem
                          onSelect={() =>
                            void copyAndClose(`#${channel.name}`, "Name")
                          }
                        >
                          Copy name
                        </MenuItem>
                      ) : null}
                      <MenuItem
                        onSelect={() =>
                          void copyAndClose(
                            channel.id,
                            isDm ? "Conversation ID" : "Channel ID",
                          )
                        }
                      >
                        {isDm ? "Copy conversation ID" : "Copy channel ID"}
                      </MenuItem>
                    </div>
                  ) : null}
                </div>
                <MenuItem
                  onSelect={
                    prefs.prefs
                      ? () => {
                          actions.close();
                          void prefs.toggleStar();
                        }
                      : undefined
                  }
                >
                  {prefs.prefs?.starred ? `Unstar ${noun}` : `Star ${noun}`}
                </MenuItem>
                <hr />
                <MenuItem disabled>{`Summarize ${noun}`}</MenuItem>
                {!isDm ? (
                  <>
                    <MenuItem disabled>Add template</MenuItem>
                    <MenuItem disabled>Add a workflow</MenuItem>
                  </>
                ) : null}
                <hr />
                {!isDm ? (
                  <MenuItem
                    onSelect={() => {
                      actions.close();
                      openTab("settings");
                    }}
                  >
                    Edit settings
                  </MenuItem>
                ) : null}
                <MenuItem disabled>Open in split view</MenuItem>
                {!isDm &&
                channel.is_member &&
                !channel.is_archived &&
                onManage ? (
                  <>
                    <hr />
                    <button
                      type="button"
                      role="menuitem"
                      className="is-danger"
                      onClick={() => {
                        actions.close();
                        void onManage("leave", { channel: channel.id });
                      }}
                    >
                      Leave channel
                    </button>
                  </>
                ) : null}
              </div>
            ) : null}
          </div>
        </div>
        {status ? (
          <span role="status" className="channel-header-status">
            {status}
          </span>
        ) : null}
      </header>
      <div className="channel-tabs">
        <span className="messages-tab">
          <Icon name="chat" />
          Messages
        </span>
        {pins.length ? (
          <button
            type="button"
            className={`messages-tab pins-tab${pinsOpen ? " is-active" : ""}`}
            aria-pressed={pinsOpen}
            onClick={() => setPinsOpen(!pinsOpen)}
          >
            Pins
          </button>
        ) : null}
        <Unavailable name="Add canvas">
          <Icon name="files" />
          Add canvas
        </Unavailable>
        <div
          className="channel-popup"
          ref={addTab.root}
          onKeyDown={addTab.onKeyDown}
        >
          <button
            ref={addTab.opener}
            type="button"
            className="header-icon-button"
            aria-label="Add a tab"
            title="Add a tab"
            aria-haspopup="menu"
            aria-expanded={addTab.open}
            onClick={() => addTab.setOpen(!addTab.open)}
          >
            <Icon name="plus" />
          </button>
          {addTab.open ? (
            <div
              className="channel-popup-menu"
              role="menu"
              aria-label="Add a tab"
            >
              <MenuItem disabled>Canvas</MenuItem>
              <MenuItem disabled>Link</MenuItem>
              <MenuItem disabled>Folder</MenuItem>
              <MenuItem disabled>List</MenuItem>
              <MenuItem disabled>Workflow</MenuItem>
              <MenuItem disabled>Templates</MenuItem>
              <hr />
              <MenuItem
                onSelect={() => {
                  addTab.close();
                  openTab("tabs");
                }}
              >
                Customize tabs
              </MenuItem>
            </div>
          ) : null}
        </div>
      </div>
      {pinsOpen && pins.length ? (
        <section className="pins-tab-panel" aria-labelledby="pins-tab-heading">
          <h2 id="pins-tab-heading">Pinned messages</h2>
          <ul>
            {pins.map((pin) => (
              <li key={pin.ts}>
                <button
                  type="button"
                  onClick={() => {
                    setPinsOpen(false);
                    onOpenMessage?.(pin.thread_ts ?? undefined, pin.ts);
                  }}
                >
                  <strong>
                    {users.find((u) => u.id === pin.user)?.real_name ??
                      pin.user}
                  </strong>{" "}
                  <span>{pin.text}</span>
                  <small>
                    Pinned by{" "}
                    {pin.created_by === currentUserId
                      ? "you"
                      : (users.find((u) => u.id === pin.created_by)
                          ?.real_name ?? pin.created_by)}
                  </small>
                </button>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </>
  );
}

/** A "Label ▸" menu item with a nested menu (ArrowRight opens, ArrowLeft/Esc closes). */
function Submenu({
  label,
  popup,
  onOpen,
  children,
}: {
  label: string;
  popup: ReturnType<typeof usePopup>;
  onOpen(): void;
  children: ReactNode;
}) {
  return (
    <div className="channel-submenu" ref={popup.root}>
      <button
        type="button"
        role="menuitem"
        aria-haspopup="menu"
        aria-expanded={popup.open}
        onClick={() => {
          popup.setOpen(!popup.open);
          onOpen();
        }}
        onKeyDown={(event) => {
          if (event.key === "ArrowRight") {
            event.preventDefault();
            popup.setOpen(true);
            onOpen();
            setTimeout(() =>
              popup.root.current
                ?.querySelector<HTMLElement>("[role=menu] [role=menuitem]")
                ?.focus(),
            );
          }
        }}
      >
        {label} <span aria-hidden="true">▸</span>
      </button>
      {popup.open ? (
        <div
          className="channel-popup-menu is-sub"
          role="menu"
          aria-label={label}
          onKeyDown={(event) => {
            if (event.key === "ArrowLeft" || event.key === "Escape") {
              event.preventDefault();
              event.stopPropagation();
              popup.close();
            }
          }}
        >
          {children}
        </div>
      ) : null}
    </div>
  );
}

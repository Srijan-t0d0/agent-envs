// Batch 1: the channel sidebar, extracted from App.tsx. Slack parity for
// selection (exactly one current item), nav items, the Channels / Direct
// messages sections, their context menus and "Manage my sidebar".
import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type MouseEvent,
  type ReactNode,
} from "react";
import {
  loadChannelPrefs,
  loadClosedConversations,
  loadSaved,
  markConversation,
  saveChannelPrefs,
  setChannelStarred,
  setConversationClosed,
  type Channel,
  type ChannelNotificationLevel,
  type ChannelPrefs,
  type ReadState,
  type Workspace,
  conversationLink,
} from "./api";
import { CHANNEL_PREFS_EVENT, notificationChoice } from "./ChannelPrefs";
import { statusOf } from "./identity-display";
import { SignedOut } from "./Identity";
import { Icon, Unavailable } from "./icons";
import { InviteDialog } from "./People";

/** The single current sidebar item: a nav view or an open conversation id. */
export type SidebarCurrent =
  | { view: "threads" | "drafts" | "directories" | "saved" }
  | { conversation: string }
  | null;

export type MenuItem =
  | { separator: true }
  | {
      label: string;
      hint?: string;
      onSelect?: () => void;
      /** Disabled items keep Slack's label; the reason goes in the tooltip. */
      disabled?: string;
      radio?: boolean;
      checked?: boolean;
      items?: MenuItem[];
    };

type Opened = {
  x: number;
  y: number;
  label: string;
  items: MenuItem[];
  opener: HTMLElement | null;
};

export function ContextMenu({
  menu,
  onClose,
}: {
  menu: Opened;
  onClose(restore: boolean): void;
}) {
  const root = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState({ left: menu.x, top: menu.y });
  const [sub, setSub] = useState<number | null>(null);
  useLayoutEffect(() => {
    const box = root.current?.getBoundingClientRect();
    if (!box) return;
    setPos({
      left: Math.max(4, Math.min(menu.x, window.innerWidth - box.width - 4)),
      top: Math.max(4, Math.min(menu.y, window.innerHeight - box.height - 4)),
    });
    root.current
      ?.querySelector<HTMLElement>(
        '[role^="menuitem"]:not([aria-disabled="true"])',
      )
      ?.focus();
  }, [menu]);
  useEffect(() => {
    const away = (event: Event) => {
      if (!root.current?.contains(event.target as Node)) onClose(false);
    };
    document.addEventListener("mousedown", away, true);
    document.addEventListener("contextmenu", away, true);
    window.addEventListener("blur", away);
    window.addEventListener("resize", away);
    return () => {
      document.removeEventListener("mousedown", away, true);
      document.removeEventListener("contextmenu", away, true);
      window.removeEventListener("blur", away);
      window.removeEventListener("resize", away);
    };
  }, [onClose]);
  function onKeyDown(event: ReactKeyboardEvent<HTMLDivElement>) {
    const target = event.target as HTMLElement;
    const list = target.closest('[role="menu"]');
    const items = [
      ...(list?.querySelectorAll<HTMLElement>(
        ':scope > [role^="menuitem"], :scope > .menu-entry > [role^="menuitem"]',
      ) ?? []),
    ];
    const index = items.indexOf(target);
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      if (list !== root.current) {
        setSub(null);
        (
          list?.parentElement?.querySelector(
            '[aria-haspopup="menu"]',
          ) as HTMLElement | null
        )?.focus();
      } else onClose(true);
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      items[(index + step + items.length) % items.length]?.focus();
    } else if (event.key === "ArrowLeft" && list !== root.current) {
      event.preventDefault();
      setSub(null);
      (
        list?.parentElement?.querySelector(
          '[aria-haspopup="menu"]',
        ) as HTMLElement | null
      )?.focus();
    } else if (event.key === "Tab") {
      event.preventDefault();
      onClose(true);
    }
  }
  function render(items: MenuItem[], nested: boolean): ReactNode {
    return items.map((item, index) => {
      if ("separator" in item)
        return <div key={index} role="separator" className="menu-separator" />;
      const role = item.radio ? "menuitemradio" : "menuitem";
      const common = {
        role,
        tabIndex: -1,
        "aria-disabled": item.disabled ? true : undefined,
        "aria-checked": item.radio ? Boolean(item.checked) : undefined,
        title: item.disabled,
      } as const;
      if (item.items) {
        const open = !nested && sub === index;
        return (
          <div
            key={index}
            className="menu-entry"
            onMouseEnter={() => !nested && setSub(index)}
          >
            <button
              {...common}
              aria-haspopup="menu"
              aria-expanded={open}
              onClick={() => setSub(open ? null : index)}
              onKeyDown={(event) => {
                if (
                  event.key === "ArrowRight" ||
                  event.key === "Enter" ||
                  event.key === " "
                ) {
                  event.preventDefault();
                  setSub(index);
                  requestAnimationFrame(() =>
                    root.current
                      ?.querySelector<HTMLElement>(
                        '.sidebar-submenu [role^="menuitem"]:not([aria-disabled="true"])',
                      )
                      ?.focus(),
                  );
                }
              }}
            >
              <span>{item.label}</span>
              <span className="menu-arrow" aria-hidden="true">
                ▸
              </span>
            </button>
            {open ? (
              <div
                className="sidebar-menu sidebar-submenu"
                role="menu"
                aria-label={item.label}
              >
                {render(item.items, true)}
              </div>
            ) : null}
          </div>
        );
      }
      return (
        <button
          key={index}
          {...common}
          onMouseEnter={() => !nested && setSub(null)}
          onClick={() => {
            if (item.disabled || !item.onSelect) return;
            onClose(false);
            item.onSelect();
          }}
        >
          {item.radio ? (
            <span className="menu-radio" aria-hidden="true">
              {item.checked ? "●" : "○"}
            </span>
          ) : null}
          <span>{item.label}</span>
          {item.hint ? <kbd>{item.hint}</kbd> : null}
        </button>
      );
    });
  }
  return (
    <div
      ref={root}
      className="sidebar-menu"
      role="menu"
      aria-label={menu.label}
      style={{ left: pos.left, top: pos.top }}
      onKeyDown={onKeyDown}
      onContextMenu={(event) => event.preventDefault()}
    >
      {render(menu.items, false)}
    </div>
  );
}

type SortOrder = "alpha" | "recent";

type Props = {
  workspace?: Workspace;
  error: string;
  unreads: Record<string, ReadState>;
  /** The open conversation, listed even when unjoined (a channel preview). */
  selected: string | null;
  current: SidebarCurrent;
  draftCount: number;
  dmName(channel: Channel): string;
  onCompose(): void;
  onOpenSwitcher(opener: HTMLElement): void;
  onThreads(): void;
  onDrafts(): void;
  onDirectories(): void;
  onSaved(): void;
  onBrowseChannels(): void;
  onCreateChannel(): void;
  onNavigate(event: MouseEvent<HTMLAnchorElement>, channel: Channel): void;
  onDetails(channel: Channel): void;
  onLeave(channel: Channel): void;
  onEditDefaults(): void;
  /** Re-poll read state after marking conversations read. */
  onReadChanged(): void;
};

/** Slack's muted-conversation glyph: a bell with a slash. */
function MutedIcon() {
  return (
    <svg
      className="icon sidebar-muted-icon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.65"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M5 17h14l-2-4V9a5 5 0 0 0-10 0v4l-2 4Zm5 3h4M3 3l18 18" />
    </svg>
  );
}

/** Integration: batch 4 stars and notification prefs, as the sidebar sees them. */
type SidebarPrefs = {
  starred: string[];
  muted: string[];
  notifications: Record<string, ChannelNotificationLevel>;
};
const paid = "Available on paid plans";
const unavailable = "Not available in this workspace";

function tsKey(ts: string | undefined): [number, number] {
  const [s = "0", us = "0"] = (ts ?? "").split(".");
  return [Number(s) || 0, Number(us) || 0];
}

export function Sidebar(props: Props) {
  const { workspace, error, unreads, selected, current, dmName } = props;
  const [menu, setMenu] = useState<Opened>();
  const [notice, setNotice] = useState("");
  const [inviting, setInviting] = useState(false); // B5: Invite people dialog
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});
  const [sort, setSort] = useState<SortOrder>(() =>
    localStorage.getItem("chatter.sidebar.sort") === "recent"
      ? "recent"
      : "alpha",
  );
  const [closed, setClosed] = useState<string[]>([]);
  const [savedCount, setSavedCount] = useState(0);
  const [signedOut, setSignedOut] = useState(false);
  const skipReopen = useRef<string | null>(null);
  const [prefs, setPrefs] = useState<SidebarPrefs>({
    starred: [],
    muted: [],
    notifications: {},
  });
  const currentId =
    current && "conversation" in current ? current.conversation : null;
  const currentView = current && "view" in current ? current.view : null;

  // DMs closed with "Close conversation"; the server reopens on new messages.
  const latestDm = workspace?.channels
    .filter((c) => c.is_im || c.is_mpim)
    .map((c) => `${c.id}:${unreads[c.id]?.latest ?? ""}`)
    .join(",");
  useEffect(() => {
    if (!workspace) return;
    const controller = new AbortController();
    loadClosedConversations(controller.signal)
      .then(setClosed)
      .catch(() => {});
    return () => controller.abort();
  }, [workspace?.userId, latestDm]);
  // Opening a closed DM (from search, the DM picker, a link…) reopens it.
  useEffect(() => {
    if (skipReopen.current !== currentId) skipReopen.current = null;
    if (
      currentId &&
      closed.includes(currentId) &&
      skipReopen.current !== currentId
    )
      setConversationClosed(currentId, false)
        .then(setClosed)
        .catch(() => {});
  }, [currentId, closed]);
  // "Saved" appears in the sidebar once something has been saved; refetched
  // on "chatter:saved" (Add to saved / remove / to-do changes).
  const [savedVersion, setSavedVersion] = useState(0);
  useEffect(() => {
    const onSaved = () => setSavedVersion((value) => value + 1);
    window.addEventListener("chatter:saved", onSaved);
    return () => window.removeEventListener("chatter:saved", onSaved);
  }, []);
  useEffect(() => {
    if (!workspace) return;
    const controller = new AbortController();
    loadSaved("in_progress", controller.signal, "saved")
      .then((value) =>
        setSavedCount(value.counts.in_progress + value.counts.completed),
      )
      .catch(() => {});
    return () => controller.abort();
  }, [workspace?.userId, currentView, savedVersion]);
  // Stars and notification prefs: bootstrap, then live changes from the header,
  // Details or this sidebar ("chatter:channel-prefs-changed").
  useEffect(() => {
    setPrefs({
      starred: workspace?.starredChannels ?? [],
      muted: workspace?.mutedChannels ?? [],
      notifications: workspace?.channelNotifications ?? {},
    });
  }, [
    workspace?.starredChannels,
    workspace?.mutedChannels,
    workspace?.channelNotifications,
  ]);
  useEffect(() => {
    const onChange = (event: Event) => {
      const detail = (event as CustomEvent<ChannelPrefs>).detail;
      if (!detail?.channel) return;
      setPrefs((old) => {
        const without = (list: string[]) =>
          list.filter((id) => id !== detail.channel);
        const notifications = { ...old.notifications };
        if (detail.notifications === "default")
          delete notifications[detail.channel];
        else notifications[detail.channel] = detail.notifications;
        return {
          starred: detail.starred
            ? old.starred.includes(detail.channel)
              ? old.starred
              : [...old.starred, detail.channel]
            : without(old.starred),
          muted: detail.muted
            ? [...without(old.muted), detail.channel]
            : without(old.muted),
          notifications,
        };
      });
    };
    window.addEventListener(CHANNEL_PREFS_EVENT, onChange);
    return () => window.removeEventListener(CHANNEL_PREFS_EVENT, onChange);
  }, []);
  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(""), 3000);
    return () => window.clearTimeout(timer);
  }, [notice]);

  function open(
    event: MouseEvent<HTMLElement> | ReactKeyboardEvent<HTMLElement>,
    label: string,
    items: MenuItem[],
  ) {
    event.preventDefault();
    const element = event.currentTarget as HTMLElement;
    const box = element.getBoundingClientRect();
    const mouse = "clientX" in event && (event.clientX || event.clientY);
    setMenu({
      x: mouse ? (event as MouseEvent).clientX : box.left + 16,
      y: mouse ? (event as MouseEvent).clientY : box.bottom,
      label,
      items,
      opener: element,
    });
  }
  const contextKeys = (label: string, items: () => MenuItem[]) => ({
    onContextMenu: (event: MouseEvent<HTMLElement>) =>
      open(event, label, items()),
    onKeyDown: (event: ReactKeyboardEvent<HTMLElement>) => {
      if (
        event.key === "ContextMenu" ||
        (event.shiftKey && event.key === "F10")
      )
        open(event, label, items());
    },
  });
  function copy(text: string, done: string) {
    void navigator.clipboard
      ?.writeText(text)
      .then(() => setNotice(done))
      .catch(() => setNotice("Could not copy to the clipboard."));
  }
  // B3 MS8: the same workspace host as message permalinks (team.info url).
  const copyLink = (channel: Channel) =>
    void conversationLink(channel.id).then(
      (url) => copy(url, "Link copied."),
      () => setNotice("Could not copy to the clipboard."),
    );
  async function markAllRead(channels: Channel[]) {
    const targets = channels.filter(
      (c) =>
        c.is_member && unreads[c.id]?.unread_count && unreads[c.id]?.latest,
    );
    await Promise.all(
      targets.map((c) =>
        markConversation(c.id, unreads[c.id]!.latest).catch(() => {}),
      ),
    );
    setNotice(
      targets.length ? "Marked all as read." : "Everything is already read.",
    );
    props.onReadChanged();
  }
  const isStarred = (id: string) => prefs.starred.includes(id);
  const isMuted = (id: string) => prefs.muted.includes(id);
  function publish(next: ChannelPrefs) {
    window.dispatchEvent(
      new CustomEvent(CHANNEL_PREFS_EVENT, { detail: next }),
    );
  }
  function toggleStar(channel: Channel) {
    const starred = !isStarred(channel.id);
    void setChannelStarred(channel.id, starred)
      .then(() => loadChannelPrefs(channel.id))
      .then(publish)
      .catch(() =>
        setNotice(
          starred
            ? "Could not star the conversation."
            : "Could not unstar the conversation.",
        ),
      );
  }
  function setNotifications(
    channel: Channel,
    choice: "all" | "mentions" | "mute" | "unmute",
  ) {
    const changes =
      choice === "mute"
        ? { muted: true }
        : choice === "unmute"
          ? { muted: false }
          : { notifications: choice, muted: false };
    void saveChannelPrefs(channel.id, changes)
      .then(publish)
      .catch(() => setNotice("Could not change notifications."));
  }
  const notifications = (channel: Channel): MenuItem[] => {
    const choice = notificationChoice(
      {
        channel: channel.id,
        starred: isStarred(channel.id),
        notifications: prefs.notifications[channel.id] ?? "default",
        muted: isMuted(channel.id),
      },
      workspace?.preferences.notifications ?? "mentions",
    );
    return [
      {
        label: "All new posts",
        radio: true,
        checked: choice === "all",
        onSelect: () => setNotifications(channel, "all"),
      },
      {
        label: "Just mentions",
        radio: true,
        checked: choice === "mentions",
        onSelect: () => setNotifications(channel, "mentions"),
      },
      {
        label: "Mute and hide",
        radio: true,
        checked: choice === "mute",
        onSelect: () => setNotifications(channel, "mute"),
      },
    ];
  };
  function channelMenu(channel: Channel): MenuItem[] {
    return [
      { label: "Channel details", onSelect: () => props.onDetails(channel) },
      {
        label: "Copy",
        items: [
          {
            label: "Copy name",
            onSelect: () => copy(`#${channel.name}`, "Channel name copied."),
          },
          { label: "Copy link", onSelect: () => copyLink(channel) },
          { label: "Copy huddle link", disabled: unavailable },
        ],
      },
      { separator: true },
      {
        label: isStarred(channel.id) ? "Unstar channel" : "Star channel",
        onSelect: () => toggleStar(channel),
      },
      { separator: true },
      ...notifications(channel),
      { separator: true },
      {
        label: "More options",
        items: [
          {
            label: "Mark as read",
            disabled: unreads[channel.id]?.unread_count
              ? undefined
              : "Nothing unread",
            onSelect: () => void markAllRead([channel]),
          },
          { label: "Move channel", disabled: paid },
        ],
      },
      { label: "Open in split view", disabled: unavailable },
      { separator: true },
      channel.is_member
        ? { label: `Leave channel`, onSelect: () => props.onLeave(channel) }
        : {
            label: "Leave channel",
            disabled: "You are not a member of this channel",
          },
    ];
  }
  function dmMenu(channel: Channel): MenuItem[] {
    return [
      {
        label: "Conversation details",
        onSelect: () => props.onDetails(channel),
      },
      {
        label: "Copy",
        items: [
          {
            label: "Copy name",
            onSelect: () => copy(dmName(channel), "Name copied."),
          },
          { label: "Copy link", onSelect: () => copyLink(channel) },
          { label: "Copy huddle link", disabled: unavailable },
        ],
      },
      { separator: true },
      {
        label: isStarred(channel.id)
          ? "Unstar conversation"
          : "Star conversation",
        onSelect: () => toggleStar(channel),
      },
      {
        label: isMuted(channel.id)
          ? "Unmute conversation"
          : "Mute conversation",
        onSelect: () =>
          setNotifications(channel, isMuted(channel.id) ? "unmute" : "mute"),
      },
      { label: "Open in split view", disabled: unavailable },
      ...(selfDm(channel)
        ? []
        : [
            { separator: true } as const,
            {
              label: "Close conversation",
              onSelect: () =>
                void setConversationClosed(channel.id, true)
                  .then((ids) => {
                    // Closing the open DM hides it once you navigate elsewhere.
                    if (channel.id === currentId)
                      skipReopen.current = channel.id;
                    setClosed(ids);
                    setNotice(`Closed ${dmName(channel)}.`);
                  })
                  .catch(() => setNotice("Could not close the conversation.")),
            },
          ]),
    ];
  }
  const channelSectionMenu = (channels: Channel[]): MenuItem[] => [
    { label: "Create a channel", onSelect: props.onCreateChannel },
    { label: "Browse channels", onSelect: props.onBrowseChannels },
    { separator: true },
    { label: "Mark all as read", onSelect: () => void markAllRead(channels) },
    { label: "Create sidebar section", disabled: paid },
    { label: "Inactive channels", disabled: unavailable },
  ];
  const dmSectionMenu = (dms: Channel[]): MenuItem[] => [
    { label: "Start direct message", onSelect: props.onCompose },
    { separator: true },
    { label: "Mark all as read", onSelect: () => void markAllRead(dms) },
    { label: "Create sidebar section", disabled: paid },
  ];
  const manageMenu = (): MenuItem[] => [
    {
      label: "Filter and sort",
      items: [
        {
          label: "Sort alphabetically",
          radio: true,
          checked: sort === "alpha",
          onSelect: () => chooseSort("alpha"),
        },
        {
          label: "Sort by most recent",
          radio: true,
          checked: sort === "recent",
          onSelect: () => chooseSort("recent"),
        },
      ],
    },
    { label: "Create a section", disabled: paid },
    { label: "Clean up your channel list", disabled: unavailable },
    { separator: true },
    { label: "Edit defaults", onSelect: props.onEditDefaults },
  ];
  function chooseSort(value: SortOrder) {
    setSort(value);
    localStorage.setItem("chatter.sidebar.sort", value);
  }
  const recent = workspace?.recentChannels ?? [];
  const ordered = (list: Channel[], label: (c: Channel) => string) =>
    [...list].sort((a, b) => {
      if (sort === "recent") {
        const [x, y] = [recent.indexOf(a.id), recent.indexOf(b.id)];
        const [ka, kb] = [
          tsKey(unreads[a.id]?.latest),
          tsKey(unreads[b.id]?.latest),
        ];
        if (ka[0] !== kb[0] || ka[1] !== kb[1])
          return kb[0] - ka[0] || kb[1] - ka[1];
        if (x !== y) return (x < 0 ? Infinity : x) - (y < 0 ? Infinity : y);
      }
      return label(a).localeCompare(label(b));
    });
  // Slack lists joined channels only; an unjoined channel shows while previewed.
  // Slack moves starred conversations out of Channels / Direct messages.
  const channels = ordered(
    workspace?.channels.filter(
      (c) =>
        !c.is_im &&
        !c.is_mpim &&
        !c.is_archived &&
        (c.is_member || c.id === selected) &&
        !isStarred(c.id),
    ) ?? [],
    (c) => c.name,
  );
  const selfDm = (c: Channel) =>
    Boolean(
      c.is_im && c.members?.length === 1 && c.members[0] === workspace?.userId,
    );
  const dms = ordered(
    workspace?.channels.filter(
      (c) =>
        (c.is_im || c.is_mpim) &&
        !c.is_archived &&
        !isStarred(c.id) &&
        (!closed.includes(c.id) || c.id === currentId || selfDm(c)),
    ) ?? [],
    dmName,
  ).sort((a, b) => Number(selfDm(b)) - Number(selfDm(a)));
  // Starred, in star order.
  const byId = new Map((workspace?.channels ?? []).map((c) => [c.id, c]));
  const starred = prefs.starred
    .map((id) => byId.get(id))
    .filter((c): c is Channel => Boolean(c && !c.is_archived));
  // Muted conversations skip the bold unread state and badge unless you're
  // @mentioned. unreads.py counts every unread DM as a mention, so muted DMs
  // and group DMs use at_mention_count (real @mentions only).
  const mutedMentions = (id: string) => {
    const channel = byId.get(id);
    return channel?.is_im || channel?.is_mpim
      ? (unreads[id]?.at_mention_count ?? 0)
      : (unreads[id]?.mention_count ?? 0);
  };
  const isUnread = (id: string) =>
    Boolean(isMuted(id) ? mutedMentions(id) : unreads[id]?.unread_count);
  const unreadBadge = (id: string, dm: boolean) => {
    const state = unreads[id];
    const count = isMuted(id)
      ? mutedMentions(id)
      : dm
        ? state?.unread_count
        : state?.mention_count;
    const mentions = !dm || isMuted(id);
    return count ? (
      <span
        className="unread-badge"
        aria-label={`${count} ${!mentions ? "unread" : count === 1 ? "mention" : "mentions"}`}
      >
        {count}
      </span>
    ) : null;
  };
  const section = (key: string, label: string, items: () => MenuItem[]) => (
    <h2
      className="sidebar-section-header"
      {...contextKeys(`${label} section`, items)}
    >
      <button
        className="sidebar-section-toggle"
        aria-expanded={!collapsed[key]}
        onClick={() => setCollapsed((old) => ({ ...old, [key]: !old[key] }))}
      >
        <Icon name="chevron" />
        <span className="sidebar-section-name">{label}</span>
      </button>
      <button
        className="sidebar-section-options"
        aria-label={`${label} section options`}
        aria-haspopup="menu"
        onClick={(event) => open(event, `${label} section`, items())}
      >
        <Icon name="more" />
      </button>
    </h2>
  );
  // A collapsed section still shows the current and unread conversations.
  const visible = (key: string, list: Channel[]) =>
    collapsed[key]
      ? list.filter((c) => c.id === currentId || isUnread(c.id))
      : list;
  const rowClass = (id: string) =>
    [isUnread(id) ? "is-unread" : "", isMuted(id) ? "is-muted" : ""]
      .filter(Boolean)
      .join(" ") || undefined;
  const rowDescription = (id: string) =>
    [isUnread(id) ? "unread" : "", isMuted(id) ? "muted" : ""]
      .filter(Boolean)
      .join(", ") || undefined;
  const channelRow = (item: Channel) => (
    <a
      key={item.id}
      href={`?channel=${encodeURIComponent(item.id)}`}
      aria-label={`#${item.name}`}
      aria-description={rowDescription(item.id)}
      className={rowClass(item.id)}
      aria-current={currentId === item.id ? "page" : undefined}
      onClick={(event) => props.onNavigate(event, item)}
      {...contextKeys(`#${item.name}`, () => channelMenu(item))}
    >
      <Icon name={item.is_private ? "lock" : "hash"} />
      <span>{item.name}</span>
      {!item.is_member ? <small>Not joined</small> : null}
      {isMuted(item.id) ? <MutedIcon /> : null}
      {unreadBadge(item.id, false)}
    </a>
  );
  const dmRow = (item: Channel) => {
    const otherId = item.is_im
      ? (item.members?.find((id) => id !== workspace!.userId) ??
        workspace!.userId)
      : undefined;
    const other = workspace!.users.find((u) => u.id === otherId);
    const status = statusOf(other);
    return (
      <a
        key={item.id}
        href={`?channel=${encodeURIComponent(item.id)}`}
        aria-current={currentId === item.id ? "page" : undefined}
        aria-description={rowDescription(item.id)}
        className={rowClass(item.id)}
        onClick={(event) => props.onNavigate(event, item)}
        {...contextKeys(dmName(item), () => dmMenu(item))}
      >
        <Icon name={item.is_mpim ? "people" : "chat"} />
        <span>
          {dmName(item)}
          {selfDm(item) ? <span className="sidebar-you"> (you)</span> : null}
        </span>
        {status ? (
          <span
            className="status-emoji"
            title={status.text}
            aria-label={`Status: ${status.text}`}
          >
            {status.emoji}
          </span>
        ) : null}
        {(other?.dnd_snooze_until ?? 0) > workspace!.worldTime ? (
          <span className="dm-snoozed" title="Notifications paused">
            z
          </span>
        ) : null}
        {isMuted(item.id) ? <MutedIcon /> : null}
        {unreadBadge(item.id, true)}
      </a>
    );
  };
  // Batch 8 (A5): the workspace name menu.
  const team = workspace?.team ?? "Chatter";
  const workspaceMenu = (): MenuItem[] => [
    { label: "Invite people", onSelect: () => setInviting(true) },
    { separator: true },
    { label: "Preferences", onSelect: props.onEditDefaults },
    {
      label: "Tools & settings",
      items: [
        {
          label: "Workspace settings",
          disabled: "Only workspace admins can change settings",
        },
        {
          label: "Manage members",
          disabled: "Only workspace admins can manage members",
        },
        { label: "Manage apps", disabled: unavailable },
        { label: "Customize workspace", disabled: unavailable },
      ],
    },
    { separator: true },
    { label: "Open the desktop app", disabled: unavailable },
    { label: "Sign in on mobile", disabled: unavailable },
    { separator: true },
    { label: `Sign out of ${team}`, onSelect: () => setSignedOut(true) },
  ];
  const starredSectionMenu = (): MenuItem[] => [
    { label: "Mark all as read", onSelect: () => void markAllRead(starred) },
  ];
  return (
    <aside className="sidebar" aria-label="Channel sidebar">
      <header className="sidebar-header">
        <button
          className="workspace-name"
          aria-label={`${team} workspace menu`}
          aria-haspopup="menu"
          aria-expanded={menu?.label === `${team} workspace`}
          onClick={(event) => open(event, `${team} workspace`, workspaceMenu())}
        >
          <strong>{team}</strong>
          <Icon name="chevron" />
        </button>
        <button
          className="sidebar-manage"
          aria-label="Manage my sidebar"
          aria-haspopup="menu"
          onClick={(event) => open(event, "Manage my sidebar", manageMenu())}
        >
          <Icon name="settings" />
        </button>
        <button aria-label="New message" onClick={props.onCompose}>
          <Icon name="compose" />
        </button>
      </header>
      <div className="sidebar-content">
        <button
          className="find-conversation"
          aria-keyshortcuts="Control+K Meta+K"
          onClick={(event) => props.onOpenSwitcher(event.currentTarget)}
        >
          <Icon name="search" />
          Find a conversation…
        </button>
        <nav className="sidebar-shortcuts" aria-label="Sidebar views">
          <button
            aria-current={currentView === "threads" ? "page" : undefined}
            aria-keyshortcuts="Control+Shift+T Meta+Shift+T"
            onClick={props.onThreads}
          >
            <Icon name="chat" />
            Threads
          </button>
          <Unavailable name="Huddles">
            <Icon name="headphones" />
            Huddles
          </Unavailable>
          <button
            aria-label="Drafts & sent"
            aria-current={currentView === "drafts" ? "page" : undefined}
            aria-description={`${props.draftCount} saved drafts`}
            onClick={props.onDrafts}
          >
            <Icon name="compose" />
            Drafts &amp; sent{" "}
            {props.draftCount ? (
              <span className="draft-count" aria-hidden="true">
                {props.draftCount}
              </span>
            ) : null}
          </button>
          {savedCount || currentView === "saved" ? (
            <button
              aria-current={currentView === "saved" ? "page" : undefined}
              onClick={props.onSaved}
            >
              <Icon name="star" />
              Saved
            </button>
          ) : null}
          <button
            aria-current={currentView === "directories" ? "page" : undefined}
            onClick={props.onDirectories}
          >
            <Icon name="directory" />
            Directories
          </button>
        </nav>
        <nav className="channel-list sidebar-starred" aria-label="Starred">
          {section("starred", "Starred", starredSectionMenu)}
          {visible("starred", starred).map((item) =>
            item.is_im || item.is_mpim ? dmRow(item) : channelRow(item),
          )}
          {workspace && !starred.length && !collapsed.starred ? (
            <p className="starred-empty">Drag and drop important stuff here</p>
          ) : null}
        </nav>
        <nav className="channel-list" aria-label="Channels">
          {section("channels", "Channels", () => channelSectionMenu(channels))}
          {!workspace && !error ? <p role="status">Loading channels…</p> : null}
          {visible("channels", channels).map(channelRow)}
          {workspace && !channels.length ? <p>No channels joined.</p> : null}
        </nav>
        {!collapsed.channels ? (
          <button
            className="sidebar-add"
            aria-haspopup="menu"
            onClick={(event) =>
              open(event, "Add channels", [
                {
                  label: "Create a new channel",
                  onSelect: props.onCreateChannel,
                },
                { label: "Browse channels", onSelect: props.onBrowseChannels },
              ])
            }
          >
            <Icon name="plus" />
            Add channels
          </button>
        ) : null}
        <nav className="channel-list" aria-label="Direct messages">
          {section("dms", "Direct messages", () => dmSectionMenu(dms))}
          {visible("dms", dms).map(dmRow)}
          {!collapsed.dms ? (
            <>
              <button onClick={props.onCompose}>New direct message</button>
              {/* B5 (ID9): Invite people opens the same dialog as Directories › Invite People. */}
              <button
                className="sidebar-invite"
                onClick={() => setInviting(true)}
              >
                <Icon name="plus" />
                Invite people
              </button>
            </>
          ) : null}
        </nav>
        {inviting ? (
          <InviteDialog
            onClose={() => setInviting(false)}
            onInvited={(invited) => {
              setInviting(false);
              setNotice(
                invited.length === 1
                  ? `Invitation sent to ${invited[0].profile?.email ?? invited[0].name}.`
                  : `${invited.length} invitations sent.`,
              );
            }}
          />
        ) : null}
        {notice ? (
          <p className="sidebar-notice" role="status">
            {notice}
          </p>
        ) : null}
      </div>
      <div className="scope-note">Local test workspace · Limited slice</div>
      {menu ? (
        <ContextMenu
          menu={menu}
          onClose={(restore) => {
            const opener = menu.opener;
            setMenu(undefined);
            if (restore && opener?.isConnected) opener.focus();
          }}
        />
      ) : null}
      {signedOut ? (
        <SignedOut team={team} onSignIn={() => setSignedOut(false)} />
      ) : null}
    </aside>
  );
}

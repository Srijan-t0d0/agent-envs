// Parity batch 8: the workspace rail and top-bar chrome, extracted from App.tsx.
// A2 rail tabs (role=tab), A3 "+" Create new menu, A6 Back / Forward / History,
// A8 Help panel, A9 focus mode and A10 the rail tab context menu.
import {
  useEffect,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type MouseEvent,
  type ReactNode,
} from "react";
import { Icon, type IconName } from "./icons";
import { ContextMenu, type MenuItem } from "./Sidebar";
import "./rail.css";
import { SHORTCUT_GROUPS } from "./shortcuts";

export type RailTabId =
  | "home"
  | "dms"
  | "activity"
  | "files"
  | "later"
  | "agents";

const TABS: { id: RailTabId; name: string; icon: IconName }[] = [
  { id: "home", name: "Home", icon: "home" },
  { id: "dms", name: "DMs", icon: "chat" },
  { id: "activity", name: "Activity", icon: "bell" },
  { id: "files", name: "Files", icon: "files" },
  { id: "later", name: "To-dos", icon: "todo" },
  { id: "agents", name: "Agents & tools", icon: "apps" },
];
const DEFAULT_ORDER = TABS.map((tab) => tab.id);
const paid = "Available on paid plans";
const unavailable = "Not available in this workspace";

type Opened = {
  x: number;
  y: number;
  label: string;
  items: MenuItem[];
  opener: HTMLElement | null;
};
type RailPrefs = {
  order: RailTabId[];
  hidden: RailTabId[];
  iconsOnly: boolean;
};

function loadPrefs(): RailPrefs {
  try {
    const raw = JSON.parse(
      localStorage.getItem("chatter.rail") ?? "{}",
    ) as Partial<RailPrefs>;
    const order = (raw.order ?? []).filter((id): id is RailTabId =>
      DEFAULT_ORDER.includes(id),
    );
    return {
      order: [...order, ...DEFAULT_ORDER.filter((id) => !order.includes(id))],
      hidden: (raw.hidden ?? []).filter(
        (id): id is RailTabId => DEFAULT_ORDER.includes(id) && id !== "home",
      ),
      iconsOnly: raw.iconsOnly === true,
    };
  } catch {
    return { order: DEFAULT_ORDER, hidden: [], iconsOnly: false };
  }
}

function anchor(
  event: MouseEvent<HTMLElement> | ReactKeyboardEvent<HTMLElement>,
  label: string,
  items: MenuItem[],
): Opened {
  event.preventDefault();
  const element = event.currentTarget as HTMLElement;
  const box = element.getBoundingClientRect();
  const mouse = "clientX" in event && (event.clientX || event.clientY);
  return {
    x: mouse ? (event as MouseEvent).clientX : box.right + 4,
    y: mouse ? (event as MouseEvent).clientY : box.top,
    label,
    items,
    opener: element,
  };
}

function Menu({
  menu,
  onClose,
}: {
  menu: Opened | undefined;
  onClose(): void;
}) {
  if (!menu) return null;
  return (
    <ContextMenu
      menu={menu}
      onClose={(restore) => {
        onClose();
        if (restore && menu.opener?.isConnected) menu.opener.focus();
      }}
    />
  );
}

type RailProps = {
  current: RailTabId;
  activityUnread: number;
  onOpen(tab: RailTabId): void;
  onNewMessage(): void;
  onNewChannel(): void;
  /** The account menu (SelfMenu) at the bottom of the rail. */
  children: ReactNode;
};

export function Rail({
  current,
  activityUnread,
  onOpen,
  onNewMessage,
  onNewChannel,
  children,
}: RailProps) {
  const [prefs, setPrefs] = useState<RailPrefs>(loadPrefs);
  const [menu, setMenu] = useState<Opened>();
  const [customize, setCustomize] = useState(false);
  const [focusMode, setFocusMode] = useState(
    () => localStorage.getItem("chatter.focus-mode") === "on",
  );
  const list = useRef<HTMLDivElement>(null);
  useEffect(
    () => localStorage.setItem("chatter.rail", JSON.stringify(prefs)),
    [prefs],
  );
  useEffect(() => {
    localStorage.setItem("chatter.focus-mode", focusMode ? "on" : "off");
    document.documentElement.classList.toggle("focus-mode", focusMode);
  }, [focusMode]);
  // A hidden tab still shows while its view is open.
  const tabs = prefs.order
    .map((id) => TABS.find((tab) => tab.id === id)!)
    .filter((tab) => !prefs.hidden.includes(tab.id) || tab.id === current);
  function move(id: RailTabId, step: -1 | 1) {
    setPrefs((old) => {
      const shown = old.order.filter(
        (item) => !old.hidden.includes(item) || item === current,
      );
      const at = shown.indexOf(id);
      const other = shown[at + step];
      if (!other) return old;
      const order = [...old.order];
      const [a, b] = [order.indexOf(id), order.indexOf(other)];
      [order[a], order[b]] = [order[b], order[a]];
      return { ...old, order };
    });
  }
  function hide(id: RailTabId, hidden: boolean) {
    setPrefs((old) => ({
      ...old,
      hidden: hidden
        ? [...old.hidden.filter((x) => x !== id), id]
        : old.hidden.filter((x) => x !== id),
    }));
  }
  function tabMenu(id: RailTabId): MenuItem[] {
    const at = tabs.findIndex((tab) => tab.id === id);
    return [
      {
        label: "Icons and text",
        radio: true,
        checked: !prefs.iconsOnly,
        onSelect: () => setPrefs((old) => ({ ...old, iconsOnly: false })),
      },
      {
        label: "Icons only",
        radio: true,
        checked: prefs.iconsOnly,
        onSelect: () => setPrefs((old) => ({ ...old, iconsOnly: true })),
      },
      { separator: true },
      id === "home"
        ? { label: "Hide tab", disabled: "Home can't be hidden" }
        : { label: "Hide tab", onSelect: () => hide(id, true) },
      {
        label: "Move up",
        disabled: at <= 0 ? "Already first" : undefined,
        onSelect: () => move(id, -1),
      },
      {
        label: "Move down",
        disabled: at >= tabs.length - 1 ? "Already last" : undefined,
        onSelect: () => move(id, 1),
      },
      { separator: true },
      { label: "Customize tabs…", onSelect: () => setCustomize(true) },
      { label: "Open in split view", disabled: unavailable },
    ];
  }
  const createMenu = (): MenuItem[] => [
    { label: "Message", onSelect: onNewMessage },
    { label: "Channel", onSelect: onNewChannel },
    { label: "Huddle", disabled: unavailable },
    { separator: true },
    { label: "Canvas", disabled: paid },
    { label: "List", disabled: paid },
    { separator: true },
    { label: "Invite people", disabled: unavailable },
  ];
  function onTabKey(
    event: ReactKeyboardEvent<HTMLButtonElement>,
    id: RailTabId,
  ) {
    if (
      event.key === "ContextMenu" ||
      (event.shiftKey && event.key === "F10")
    ) {
      setMenu(
        anchor(
          event,
          `${TABS.find((tab) => tab.id === id)!.name} tab`,
          tabMenu(id),
        ),
      );
      return;
    }
    const buttons = [
      ...(list.current?.querySelectorAll<HTMLButtonElement>('[role="tab"]') ??
        []),
    ];
    const index = buttons.indexOf(event.currentTarget);
    const next =
      event.key === "ArrowDown"
        ? buttons[(index + 1) % buttons.length]
        : event.key === "ArrowUp"
          ? buttons[(index - 1 + buttons.length) % buttons.length]
          : event.key === "Home"
            ? buttons[0]
            : event.key === "End"
              ? buttons[buttons.length - 1]
              : undefined;
    if (next) {
      event.preventDefault();
      next.focus();
    }
  }
  return (
    <nav
      className={`app-rail${prefs.iconsOnly ? " is-icons-only" : ""}`}
      aria-label="Workspace applications"
    >
      <div className="workspace-badge" aria-hidden="true">
        C
      </div>
      <div
        ref={list}
        className="rail-tabs"
        role="tablist"
        aria-orientation="vertical"
        aria-label="Workspace tabs"
      >
        {tabs.map(({ id, name, icon }) => (
          <button
            key={id}
            role="tab"
            id={`rail-tab-${id}`}
            aria-selected={current === id}
            aria-controls="channel-main"
            tabIndex={current === id ? 0 : -1}
            className={`rail-item rail-button${current === id ? " is-active" : ""}`}
            aria-label={
              id === "activity" && activityUnread
                ? `Activity, ${activityUnread} unread`
                : name
            }
            title={prefs.iconsOnly ? name : undefined}
            onClick={() => onOpen(id)}
            onKeyDown={(event) => onTabKey(event, id)}
            onContextMenu={(event) =>
              setMenu(anchor(event, `${name} tab`, tabMenu(id)))
            }
          >
            <Icon name={icon} />
            {prefs.iconsOnly ? null : <span>{name}</span>}
            {id === "activity" && activityUnread ? (
              <span className="unread-badge rail-badge">{activityUnread}</span>
            ) : null}
          </button>
        ))}
      </div>
      <div className="rail-bottom">
        <button
          className="rail-create"
          aria-label="Create new"
          title="Create new"
          aria-haspopup="menu"
          aria-expanded={menu?.label === "Create new"}
          onClick={(event) =>
            setMenu(anchor(event, "Create new", createMenu()))
          }
        >
          <Icon name="plus" />
        </button>
        <button
          className="rail-focus"
          aria-pressed={focusMode}
          aria-label={focusMode ? "Turn off focus mode" : "Turn on focus mode"}
          title={focusMode ? "Turn off focus mode" : "Turn on focus mode"}
          onClick={() => setFocusMode(!focusMode)}
        >
          <Icon name="focus" />
        </button>
        {children}
      </div>
      {focusMode ? (
        <p className="sr-only" role="status">
          Focus mode is on. Unread badges are hidden.
        </p>
      ) : null}
      <Menu menu={menu} onClose={() => setMenu(undefined)} />
      {customize ? (
        <CustomizeTabs
          prefs={prefs}
          onChange={setPrefs}
          onClose={() => setCustomize(false)}
        />
      ) : null}
    </nav>
  );
}

function CustomizeTabs({
  prefs,
  onChange,
  onClose,
}: {
  prefs: RailPrefs;
  onChange(next: RailPrefs): void;
  onClose(): void;
}) {
  const dialog = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    dialog.current
      ?.querySelector<HTMLElement>("input:not([disabled])")
      ?.focus();
    return () => opener?.focus();
  }, []);
  return (
    <div className="rail-dialog-backdrop" onMouseDown={onClose}>
      <div
        ref={dialog}
        className="rail-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="customize-tabs-title"
        onMouseDown={(event) => event.stopPropagation()}
        onKeyDown={(event) => {
          if (event.key === "Escape") {
            event.preventDefault();
            onClose();
          }
        }}
      >
        <h2 id="customize-tabs-title">Customize navigation tabs</h2>
        <fieldset>
          <legend>Show these tabs</legend>
          {prefs.order.map((id) => {
            const tab = TABS.find((item) => item.id === id)!;
            return (
              <label key={id}>
                <input
                  type="checkbox"
                  checked={!prefs.hidden.includes(id)}
                  disabled={id === "home"}
                  onChange={(event) =>
                    onChange({
                      ...prefs,
                      hidden: event.target.checked
                        ? prefs.hidden.filter((x) => x !== id)
                        : [...prefs.hidden, id],
                    })
                  }
                />
                {tab.name}
              </label>
            );
          })}
        </fieldset>
        <fieldset>
          <legend>Tab appearance</legend>
          <label>
            <input
              type="radio"
              name="rail-appearance"
              checked={!prefs.iconsOnly}
              onChange={() => onChange({ ...prefs, iconsOnly: false })}
            />
            Icons and text
          </label>
          <label>
            <input
              type="radio"
              name="rail-appearance"
              checked={prefs.iconsOnly}
              onChange={() => onChange({ ...prefs, iconsOnly: true })}
            />
            Icons only
          </label>
        </fieldset>
        <div className="rail-dialog-actions">
          <button
            type="button"
            onClick={() =>
              onChange({ order: DEFAULT_ORDER, hidden: [], iconsOnly: false })
            }
          >
            Reset to default
          </button>
          <button type="button" className="primary" onClick={onClose}>
            Done
          </button>
        </div>
      </div>
    </div>
  );
}

// A6: Back / Forward / History. Same-document entries come from the Navigation
// API where the browser has it; traversals fire popstate, which App handles.
type NavEntry = { key: string; url: string | null; index: number };
type NavigationLike = {
  canGoBack: boolean;
  canGoForward: boolean;
  currentEntry: NavEntry | null;
  entries(): NavEntry[];
  traverseTo(key: string): unknown;
  addEventListener(type: "currententrychange", listener: () => void): void;
  removeEventListener(type: "currententrychange", listener: () => void): void;
};
const navigationApi = (): NavigationLike | undefined =>
  (window as unknown as { navigation?: NavigationLike }).navigation;

// Client-side "Recent" list: every view/conversation visited this session.
const recentVisits: string[] = (() => {
  try {
    const stored: unknown = JSON.parse(
      sessionStorage.getItem("chatter.recent") ?? "[]",
    );
    return Array.isArray(stored)
      ? stored.filter((item): item is string => typeof item === "string")
      : [];
  } catch {
    return [];
  }
})();
function recordVisit() {
  const href = window.location.href;
  if (recentVisits[0] === href) return;
  const index = recentVisits.indexOf(href);
  if (index >= 0) recentVisits.splice(index, 1);
  recentVisits.unshift(href);
  recentVisits.length = Math.min(recentVisits.length, 50);
  try {
    sessionStorage.setItem("chatter.recent", JSON.stringify(recentVisits));
  } catch {
    // Storage may be unavailable; the in-memory list still works.
  }
}

export function HistoryControls({ describe }: { describe(url: URL): string }) {
  const [, setTick] = useState(0);
  // App re-renders on every navigation, so this sees pushState changes too.
  useEffect(recordVisit);
  const [menu, setMenu] = useState<Opened>();
  useEffect(() => {
    const nav = navigationApi();
    const update = () => {
      recordVisit();
      setTick((value) => value + 1);
    };
    nav?.addEventListener("currententrychange", update);
    window.addEventListener("popstate", update);
    return () => {
      nav?.removeEventListener("currententrychange", update);
      window.removeEventListener("popstate", update);
    };
  }, []);
  const nav = navigationApi();
  const canBack = nav ? nav.canGoBack : true;
  const canForward = nav ? nav.canGoForward : true;
  function historyItems(): MenuItem[] {
    recordVisit();
    const current = describe(new URL(window.location.href));
    const seen = new Set<string>([current]);
    const items: MenuItem[] = [];
    for (const href of recentVisits) {
      const url = new URL(href);
      const label = describe(url);
      if (seen.has(label)) continue;
      seen.add(label);
      items.push({
        label,
        onSelect: () => {
          window.history.pushState(null, "", url);
          window.dispatchEvent(new PopStateEvent("popstate"));
        },
      });
      if (items.length >= 10) break;
    }
    return items.length
      ? items
      : [
          {
            label: "No recent history",
            disabled: "Visit a few conversations or views first",
          },
        ];
  }
  return (
    <div className="history-tools" aria-label="History controls" role="group">
      <button
        className="history-button"
        aria-label="Back in history"
        title="Back"
        aria-keyshortcuts="Alt+ArrowLeft Meta+BracketLeft"
        disabled={!canBack}
        onClick={() => window.history.back()}
      >
        <Icon name="back" />
      </button>
      <button
        className="history-button"
        aria-label="Forward in history"
        title="Forward"
        aria-keyshortcuts="Alt+ArrowRight Meta+BracketRight"
        disabled={!canForward}
        onClick={() => window.history.forward()}
      >
        <Icon name="forward" />
      </button>
      <button
        className="history-button"
        aria-label="History"
        title="History"
        aria-haspopup="menu"
        aria-expanded={Boolean(menu)}
        onClick={(event) => {
          const box = event.currentTarget.getBoundingClientRect();
          setMenu({
            x: box.left,
            y: box.bottom + 4,
            label: "Recent",
            items: historyItems(),
            opener: event.currentTarget,
          });
        }}
      >
        <Icon name="clock" />
      </button>
      <Menu menu={menu} onClose={() => setMenu(undefined)} />
    </div>
  );
}

// A8: the Help panel (a flyout from the top bar's help button).
const HELP_TOPICS: { title: string; body: string }[] = [
  {
    title: "Send a message",
    body: "Open a channel or direct message, type in the message field and press Enter. Shift+Enter adds a new line.",
  },
  {
    title: "Start a direct message",
    body: "Click the compose button at the top of the sidebar, or + Create new ▸ Message in the rail, then pick people.",
  },
  {
    title: "Create or join a channel",
    body: "Use + Create new ▸ Channel, or Add channels ▸ Browse channels in the sidebar to find and join one.",
  },
  {
    title: "Reply in a thread",
    body: "Hover a message and click Reply in thread. Tick “Also send to #channel” to share the reply with everyone.",
  },
  {
    title: "Search messages and files",
    body: "Type in the search bar at the top and press Enter. Use the filters (From, In, Date…) and Sort to narrow results.",
  },
  {
    title: "Save messages and add to-dos",
    body: "Use Save for later on a message. Saved items appear under Saved in the sidebar; to-dos live in the To-dos tab.",
  },
  {
    title: "Mute a conversation",
    body: "Right-click a channel or DM in the sidebar and choose Mute. Muted conversations only show a badge for @mentions.",
  },
  {
    title: "Set your status or pause notifications",
    body: "Click your avatar at the bottom of the rail to update your status, set yourself away or pause notifications.",
  },
];
const SHORTCUTS: [string, string][] = [
  ["Jump to a conversation", "Ctrl/⌘ K"],
  ["Open Threads", "Ctrl/⌘ Shift T"],
  ["Back / Forward in history", "Alt ← / Alt →"],
  ["New line in a message", "Shift Enter"],
  ["Open the context menu", "Shift F10"],
  ["Show keyboard shortcuts", "Ctrl/⌘ /"],
];

function ShortcutList() {
  return (
    <dl>
      {SHORTCUTS.map(([action, keys]) => (
        <div key={action}>
          <dt>{action}</dt>
          <dd>
            <kbd>{keys}</kbd>
          </dd>
        </div>
      ))}
    </dl>
  );
}

// KB5: ⌘/ toggles Slack's right-side "Keyboard Shortcuts" panel (not modal).
function ShortcutsPanel({ onClose }: { onClose(): void }) {
  return (
    <aside
      className="shortcuts-panel"
      role="complementary"
      aria-labelledby="shortcuts-panel-title"
    >
      <header>
        <h2 id="shortcuts-panel-title">Keyboard Shortcuts</h2>
        <button aria-label="Close" title="Close" autoFocus onClick={onClose}>
          ×
        </button>
      </header>
      <p className="shortcuts-hint">
        <kbd>⌘</kbd> <kbd>/</kbd> to toggle this panel
      </p>
      {SHORTCUT_GROUPS.map((group) => (
        <section key={group.title} aria-label={group.title}>
          <h3>{group.title}</h3>
          <dl>
            {group.rows.map(([action, keys], index) => (
              <div key={`${action}-${index}`}>
                <dt>{action}</dt>
                <dd>
                  {keys.split(" or ").map((combo, at) => (
                    <span key={combo}>
                      {at ? " or " : null}
                      {combo.split(" ").map((key, k) => (
                        <kbd key={k}>{key}</kbd>
                      ))}
                    </span>
                  ))}
                </dd>
              </div>
            ))}
          </dl>
        </section>
      ))}
    </aside>
  );
}

export function HelpButton() {
  const [open, setOpen] = useState(false);
  const [shortcuts, setShortcuts] = useState(false);
  const opener = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (
        (event.metaKey || event.ctrlKey) &&
        !event.altKey &&
        (event.key === "/" || event.code === "Slash")
      ) {
        event.preventDefault();
        setShortcuts((value) => !value);
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
  return (
    <>
      {shortcuts ? (
        <ShortcutsPanel onClose={() => setShortcuts(false)} />
      ) : null}
      <button
        ref={opener}
        className="help-button"
        aria-label="Help"
        title="Help"
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <Icon name="help" />
      </button>
      {open ? (
        <HelpPanel
          onClose={() => {
            setOpen(false);
            opener.current?.focus();
          }}
        />
      ) : null}
    </>
  );
}

function HelpPanel({ onClose }: { onClose(): void }) {
  const [query, setQuery] = useState("");
  const [expanded, setExpanded] = useState<string | null>(null);
  const needle = query.trim().toLowerCase();
  const topics = HELP_TOPICS.filter(
    (topic) =>
      !needle || `${topic.title} ${topic.body}`.toLowerCase().includes(needle),
  );
  // Row 48: Escape closes the panel wherever focus is.
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (
        event.key === "Escape" &&
        !event.defaultPrevented &&
        !document.querySelector("dialog[open]")
      ) {
        event.preventDefault();
        close.current();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
  return (
    <aside
      className="help-panel"
      role="dialog"
      aria-labelledby="help-panel-title"
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.preventDefault();
          onClose();
        }
      }}
    >
      <header>
        <h2 id="help-panel-title">Help</h2>
        <button aria-label="Close help" onClick={onClose}>
          ×
        </button>
      </header>
      <input
        type="search"
        autoFocus
        aria-label="Search help"
        placeholder="How can we help?"
        value={query}
        onChange={(event) => setQuery(event.target.value)}
      />
      <section aria-labelledby="help-topics-title">
        <h3 id="help-topics-title">
          {needle ? "Matching articles" : "Popular articles"}
        </h3>
        {topics.length ? (
          <ul>
            {topics.map((topic) => (
              <li key={topic.title}>
                <button
                  aria-expanded={expanded === topic.title}
                  onClick={() =>
                    setExpanded(expanded === topic.title ? null : topic.title)
                  }
                >
                  {topic.title}
                </button>
                {expanded === topic.title ? <p>{topic.body}</p> : null}
              </li>
            ))}
          </ul>
        ) : (
          <p>No help articles match “{query.trim()}”.</p>
        )}
      </section>
      <section aria-labelledby="help-shortcuts-title">
        <h3 id="help-shortcuts-title">Keyboard shortcuts</h3>
        <ShortcutList />
      </section>
      <footer>
        <button disabled title={unavailable}>
          Contact us
        </button>
        <button disabled title={unavailable}>
          Report a bug
        </button>
      </footer>
    </aside>
  );
}

import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import {
  searchFiles,
  searchMessages,
  type Channel,
  type HostedFile,
  type SearchMatch,
  type SearchPaging,
  type SearchSort,
  type Workspace,
} from "./api";
import { Icon } from "./icons";
import { plainText, type RichBlocks } from "./rich-text";
import { emojify } from "./emoji";
import { formatShortDateTime, personName } from "./identity-display";
import "./search.css";

const timeFormat = { format: formatShortDateTime };

export type SearchActions = {
  onOpenMessage(match: SearchMatch): void;
  onOpenChannel(channel: Channel): void;
  onOpenPerson(userId: string): void;
};

function helpers(workspace: Workspace) {
  const userName = (id: string) => {
    const user = workspace.users.find((item) => item.id === id);
    return user?.display_name || user?.real_name || user?.name || id;
  };
  const place = (channel: Channel | undefined) => {
    if (!channel) return "a conversation";
    if (channel.is_im || channel.is_mpim)
      return (
        channel.group_display_name ||
        (channel.members ?? [])
          .filter((m) => m !== workspace.userId)
          .map(userName)
          .join(", ") ||
        "yourself"
      );
    return `#${channel.name}`;
  };
  const plain = (text: string, blocks?: RichBlocks | null) =>
    blocks?.length
      ? plainText(blocks, {
          user: (id) => `@${userName(id)}`,
          channel: (id) => place(workspace.channels.find((c) => c.id === id)),
        })
      : text
          .replace(/<@([A-Z0-9]+)>/g, (_, id: string) => `@${userName(id)}`)
          .replace(/<#([A-Z0-9]+)(?:\|[^>]*)?>/g, (_, id: string) =>
            place(workspace.channels.find((c) => c.id === id)),
          )
          .replace(/<([^|>]+)\|([^>]+)>/g, "$2")
          .replace(/<([^>]+)>/g, "$1");
  const emojiPlain = (text: string, blocks?: RichBlocks | null) =>
    emojify(plain(text, blocks));
  return { userName, place, plain: emojiPlain };
}

/** Name-matched channels (joined first) and people, for the dropdown, tabs and switcher. */
function matchDestinations(workspace: Workspace, query: string) {
  const needle = query.trim().toLowerCase().replace(/^[#@]/, "");
  const channels = workspace.channels
    .filter(
      (c) =>
        !c.is_im &&
        !c.is_mpim &&
        (c.is_member || !c.is_private) &&
        c.name.toLowerCase().includes(needle),
    )
    .sort(
      (a, b) =>
        Number(b.is_member) - Number(a.is_member) ||
        Number(a.is_archived) - Number(b.is_archived) ||
        a.name.localeCompare(b.name),
    );
  const people = workspace.users
    .filter(
      (u) =>
        !u.deleted &&
        [u.name, u.real_name, u.display_name].some((v) =>
          v.toLowerCase().includes(needle),
        ),
    )
    .sort((a, b) => a.real_name.localeCompare(b.real_name));
  return { channels, people };
}

/** B7 (SF1): the top-bar search is a button that opens the Search dialog (as in Slack). */
export function SearchBox({
  workspace,
  initial,
  onOpen,
}: {
  workspace?: Workspace;
  initial: string;
  onOpen(opener: HTMLElement): void;
}) {
  const label = `Search ${workspace?.team ?? "Chatter"}`;
  return (
    <div className="search-box" role="search">
      <Icon name="search" />
      <button
        type="button"
        className="search-trigger"
        aria-label={initial ? `${label}: ${initial}` : label}
        aria-haspopup="dialog"
        onClick={(event) => onOpen(event.currentTarget)}
      >
        {initial || <span className="search-placeholder">{label}</span>}
      </button>
    </div>
  );
}

// Parity batch 6 (G1): result types (Messages, DMs, Files, People, Channels,
// Canvases), Slack's filter bar (From, In, Includes me, Has a link, Threads
// only, Date, More ▸) and Sort. Filters become search modifiers appended to
// the typed query, so search.messages/files stay the single source of truth.
type Tab = "messages" | "dms" | "files" | "people" | "channels" | "canvases";
const tabLabels: [Tab, string][] = [
  ["messages", "Messages"],
  ["dms", "DMs"],
  ["files", "Files"],
  ["people", "People"],
  ["channels", "Channels"],
  ["canvases", "Canvases"],
];
// B7 (SF2): Slack's results toolbar: From, In, Includes me, Has a link,
// Threads only and More ▾ (checkboxes plus With people / Message has /
// Message is / Date submenus).
type DateRange =
  | ""
  | "today"
  | "yesterday"
  | "week"
  | "month"
  | "year"
  | "3years"
  | "on"
  | "before"
  | "after"
  | "range";
const dateLabels: [DateRange, string][] = [
  ["", "Any time"],
  ["today", "Today"],
  ["yesterday", "Yesterday"],
  ["week", "Last 7 days"],
  ["month", "Last 30 days"],
  ["year", "Last 12 months"],
  ["3years", "Last 3 years"],
  ["on", "On…"],
  ["before", "Before…"],
  ["after", "After…"],
  ["range", "Range…"],
];
type Flags = {
  includesMe: boolean;
  hasLink: boolean;
  threads: boolean;
  hasFile: boolean;
  excludeBots: boolean;
  onlyMine: boolean;
  exact: boolean;
  dm: boolean;
  saved: boolean;
  todo: boolean;
  pinned: boolean;
  activity: boolean;
};
type Filters = Flags & {
  from: string;
  in: string;
  with: string;
  date: DateRange;
  on: string;
  to: string;
};
const noFilters: Filters = {
  from: "",
  in: "",
  with: "",
  date: "",
  on: "",
  to: "",
  includesMe: false,
  hasLink: false,
  threads: false,
  hasFile: false,
  excludeBots: false,
  onlyMine: false,
  exact: false,
  dm: false,
  saved: false,
  todo: false,
  pinned: false,
  activity: false,
};

function isoDay(seconds: number, offsetDays = 0) {
  return new Date((seconds + offsetDays * 86_400) * 1000)
    .toISOString()
    .slice(0, 10);
}

/** The typed query plus the filter bar as Slack search modifiers. */
export function searchModifiers(
  filters: Filters,
  tab: Tab,
  today: number,
): string[] {
  const parts: string[] = [];
  if (filters.from) parts.push(`from:<@${filters.from}>`);
  if (filters.in) parts.push(`in:<#${filters.in}>`);
  const back = { week: 7, month: 30, year: 365, "3years": 1095 } as Record<
    string,
    number
  >;
  if (filters.date === "today") parts.push(`on:${isoDay(today)}`);
  else if (filters.date === "yesterday") parts.push(`on:${isoDay(today, -1)}`);
  else if (back[filters.date])
    parts.push(`after:${isoDay(today, -back[filters.date])}`);
  else if (
    filters.on &&
    (filters.date === "on" ||
      filters.date === "before" ||
      filters.date === "after")
  )
    parts.push(`${filters.date}:${filters.on}`);
  else if (filters.date === "range") {
    // Range is inclusive: after the day before the start, before the day after the end.
    if (filters.on)
      parts.push(`after:${isoDay(Date.parse(filters.on) / 1000, -1)}`);
    if (filters.to)
      parts.push(`before:${isoDay(Date.parse(filters.to) / 1000, 1)}`);
  }
  if (tab === "files") return parts;
  if (tab === "dms" || filters.dm) parts.push("is:dm");
  if (filters.includesMe || filters.activity) parts.push("to:me");
  if (filters.hasLink) parts.push("has:link");
  if (filters.threads) parts.push("is:thread");
  if (filters.hasFile) parts.push("has:file");
  if (filters.with) parts.push(`with:<@${filters.with}>`);
  if (filters.excludeBots) parts.push("-is:bot");
  if (filters.onlyMine) parts.push("is:member");
  if (filters.saved) parts.push("is:saved");
  if (filters.todo) parts.push("is:todo");
  if (filters.pinned) parts.push("is:pinned");
  return parts;
}

/** A menu button that closes on outside click / Escape. */
function useMenu() {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  return {
    open,
    setOpen,
    root,
    onKeyDown: (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    },
  };
}

function MoreFilters({
  workspace,
  filters,
  set,
}: {
  workspace: Workspace;
  filters: Filters;
  set(patch: Partial<Filters>): void;
}) {
  const menu = useMenu();
  const [sub, setSub] = useState("");
  const pick = (patch: Partial<Filters>) => {
    menu.setOpen(false);
    setSub("");
    set(patch);
  };
  const check = (label: string, key: keyof Flags) => (
    <li role="none" key={key}>
      <button
        role="menuitemcheckbox"
        aria-checked={filters[key]}
        type="button"
        onClick={() => pick({ [key]: !filters[key] })}
      >
        <span className="search-check">{filters[key] ? "✓" : ""}</span>
        {label}
      </button>
    </li>
  );
  const submenu = (name: string, children: ReactNode) => (
    <li role="none" className="search-sub">
      <button
        role="menuitem"
        aria-haspopup="menu"
        aria-expanded={sub === name}
        type="button"
        onClick={() => setSub(sub === name ? "" : name)}
      >
        {name} ▸
      </button>
      {sub === name ? (
        <ul role="menu" aria-label={name}>
          {children}
        </ul>
      ) : null}
    </li>
  );
  const people = workspace.users
    .filter((u) => !u.deleted && u.id !== workspace.userId)
    .sort((a, b) =>
      (a.real_name || a.name).localeCompare(b.real_name || b.name),
    );
  return (
    <div className="search-more" ref={menu.root} onKeyDown={menu.onKeyDown}>
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={menu.open}
        onClick={() => {
          menu.setOpen(!menu.open);
          setSub("");
        }}
      >
        More ▾
      </button>
      {menu.open ? (
        <ul role="menu" aria-label="More filters">
          {check("Exclude bot messages", "excludeBots")}
          {check("Only my channels", "onlyMine")}
          {check("Exact matches only", "exact")}
          {submenu(
            "With people",
            people.map((u) => (
              <li role="none" key={u.id}>
                <button
                  role="menuitemradio"
                  aria-checked={filters.with === u.id}
                  type="button"
                  onClick={() =>
                    pick({ with: filters.with === u.id ? "" : u.id })
                  }
                >
                  <span className="search-check">
                    {filters.with === u.id ? "✓" : ""}
                  </span>
                  {personName(u) || u.name}
                </button>
              </li>
            )),
          )}
          {submenu(
            "Message has",
            <>
              {check("File", "hasFile")}
              {check("Link", "hasLink")}
            </>,
          )}
          {submenu(
            "Message is",
            <>
              {check("A direct message", "dm")}
              {check("In a thread", "threads")}
              {check("Saved", "saved")}
              {check("To-dos", "todo")}
              {check("Pinned", "pinned")}
              {check("In Activity", "activity")}
            </>,
          )}
          {submenu(
            "Date",
            dateLabels.map(([value, label]) => (
              <li role="none" key={value || "any"}>
                <button
                  role="menuitemradio"
                  aria-checked={filters.date === value}
                  type="button"
                  onClick={() => pick({ date: value })}
                >
                  <span className="search-check">
                    {filters.date === value ? "✓" : ""}
                  </span>
                  {label}
                </button>
              </li>
            )),
          )}
        </ul>
      ) : null}
    </div>
  );
}

const sortLabels: [SearchSort, string][] = [
  ["score", "Most relevant (default)"],
  ["newest", "Newest"],
  ["oldest", "Oldest"],
];

function SortMenu({
  sort,
  setSort,
}: {
  sort: SearchSort;
  setSort(next: SearchSort): void;
}) {
  const menu = useMenu();
  const label = sortLabels.find(([value]) => value === sort)?.[1];
  return (
    <div
      className="search-more search-sort"
      ref={menu.root}
      onKeyDown={menu.onKeyDown}
    >
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={menu.open}
        onClick={() => menu.setOpen(!menu.open)}
      >
        Sorted by {label} ▾
      </button>
      {menu.open ? (
        <ul role="menu" aria-label="Sort">
          {sortLabels.map(([value, text]) => (
            <li role="none" key={value}>
              <button
                role="menuitemradio"
                aria-checked={sort === value}
                type="button"
                onClick={() => {
                  menu.setOpen(false);
                  setSort(value);
                }}
              >
                <span className="search-check">
                  {sort === value ? "✓" : ""}
                </span>
                {text}
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

function FilterSources({
  tab,
  setTab,
  counts,
}: {
  tab: Tab;
  setTab(next: Tab): void;
  counts: Record<Tab, number | undefined>;
}) {
  const menu = useMenu();
  return (
    <div className="search-more" ref={menu.root} onKeyDown={menu.onKeyDown}>
      <button
        type="button"
        aria-label={`Filter sources: ${tabLabels.find(([value]) => value === tab)?.[1]}`}
        aria-haspopup="menu"
        aria-expanded={menu.open}
        onClick={() => menu.setOpen(!menu.open)}
      >
        {tabLabels.find(([value]) => value === tab)?.[1]} ▾
      </button>
      {menu.open ? (
        <ul role="menu" aria-label="Filter sources">
          {tabLabels.map(([value, label]) => (
            <li role="none" key={value}>
              <button
                role="menuitemradio"
                aria-checked={tab === value}
                type="button"
                onClick={() => {
                  menu.setOpen(false);
                  setTab(value);
                }}
              >
                <span className="search-check">{tab === value ? "●" : ""}</span>
                {label}
                {counts[value] !== undefined ? (
                  <span className="search-count"> {counts[value]}</span>
                ) : null}
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

function FilterBar({
  workspace,
  tab,
  filters,
  setFilters,
}: {
  workspace: Workspace;
  tab: Tab;
  filters: Filters;
  setFilters(next: Filters): void;
}) {
  const { place } = helpers(workspace);
  const people = workspace.users
    .filter((u) => !u.deleted)
    .sort((a, b) =>
      (a.real_name || a.name).localeCompare(b.real_name || b.name),
    );
  const conversations = workspace.channels
    .filter((c) =>
      tab === "dms"
        ? c.is_im || c.is_mpim
        : c.is_member || (!c.is_private && !c.is_im && !c.is_mpim),
    )
    .map((c) => ({ id: c.id, label: place(c) }))
    .sort((a, b) => a.label.localeCompare(b.label));
  const set = (patch: Partial<Filters>) => setFilters({ ...filters, ...patch });
  const messageTab = tab === "messages" || tab === "dms";
  const active = JSON.stringify(filters) !== JSON.stringify(noFilters);
  const dateInput =
    filters.date === "on" ||
    filters.date === "before" ||
    filters.date === "after" ||
    filters.date === "range";
  return (
    <>
      <select
        aria-label="From"
        value={filters.from}
        onChange={(event) => set({ from: event.target.value })}
      >
        <option value="">From</option>
        {people.map((u) => (
          <option key={u.id} value={u.id}>
            {u.id === workspace.userId
              ? `${u.real_name || u.name} (you)`
              : u.real_name || u.name}
          </option>
        ))}
      </select>
      <select
        aria-label="In"
        value={filters.in}
        onChange={(event) => set({ in: event.target.value })}
      >
        <option value="">In</option>
        {conversations.map((c) => (
          <option key={c.id} value={c.id}>
            {c.label}
          </option>
        ))}
      </select>
      {messageTab ? (
        <>
          <button
            type="button"
            aria-pressed={filters.includesMe}
            onClick={() => set({ includesMe: !filters.includesMe })}
          >
            Includes me
          </button>
          <button
            type="button"
            aria-pressed={filters.hasLink}
            onClick={() => set({ hasLink: !filters.hasLink })}
          >
            Has a link
          </button>
          <button
            type="button"
            aria-pressed={filters.threads}
            onClick={() => set({ threads: !filters.threads })}
          >
            Threads only
          </button>
          <MoreFilters workspace={workspace} filters={filters} set={set} />
        </>
      ) : (
        <select
          aria-label="Date"
          value={filters.date}
          onChange={(event) => set({ date: event.target.value as DateRange })}
        >
          {dateLabels.map(([value, label]) => (
            <option key={value} value={value}>
              {value ? label : "Date"}
            </option>
          ))}
        </select>
      )}
      {filters.date && messageTab ? (
        <span className="search-chip">
          {dateLabels.find(([value]) => value === filters.date)?.[1]}
        </span>
      ) : null}
      {dateInput ? (
        <input
          type="date"
          aria-label={
            filters.date === "range"
              ? "Start date"
              : `${dateLabels.find(([value]) => value === filters.date)?.[1].replace("…", "")} date`
          }
          value={filters.on}
          onChange={(event) => set({ on: event.target.value })}
        />
      ) : null}
      {filters.date === "range" ? (
        <input
          type="date"
          aria-label="End date"
          value={filters.to}
          onChange={(event) => set({ to: event.target.value })}
        />
      ) : null}
      {active ? (
        <button type="button" onClick={() => setFilters(noFilters)}>
          Clear filters
        </button>
      ) : null}
    </>
  );
}

// Wiring: the result type, filters and sort live in the URL (replaceState on
// the ?view=search entry), so a reload or Back restores them.
const tabs = new Set<string>(tabLabels.map(([value]) => value));
const dates = new Set<string>(
  dateLabels.map(([value]) => value).filter(Boolean),
);
const flagNames = [
  ["includesMe", "me"],
  ["hasLink", "link"],
  ["threads", "threads"],
  ["hasFile", "file"],
  ["excludeBots", "nobots"],
  ["onlyMine", "mine"],
  ["exact", "exact"],
  ["dm", "dm"],
  ["saved", "saved"],
  ["todo", "todo"],
  ["pinned", "pinned"],
  ["activity", "activity"],
] as const;
/** Search URL params besides view and q; a new search or other navigation clears them. */
export const SEARCH_URL_PARAMS = [
  "stype",
  "from",
  "in",
  "with",
  "date",
  "on",
  "to",
  "has",
  "sort",
];
export function clearSearchParams(url: URL) {
  for (const name of SEARCH_URL_PARAMS) url.searchParams.delete(name);
}
function searchStateFromUrl(): {
  tab: Tab;
  filters: Filters;
  sort: SearchSort;
} {
  const params = new URLSearchParams(window.location.search);
  const tab = params.get("stype") ?? "";
  const date = params.get("date") ?? "";
  const has = new Set((params.get("has") ?? "").split(",").filter(Boolean));
  const sort = params.get("sort");
  const filters: Filters = {
    ...noFilters,
    from: params.get("from") ?? "",
    in: params.get("in") ?? "",
    with: params.get("with") ?? "",
    date: dates.has(date) ? (date as DateRange) : "",
    on: params.get("on") ?? "",
    to: params.get("to") ?? "",
  };
  for (const [key, name] of flagNames) filters[key] = has.has(name);
  return {
    tab: tabs.has(tab) ? (tab as Tab) : "messages",
    filters,
    // Slack defaults to "Most relevant".
    sort: sort === "newest" || sort === "oldest" ? sort : "score",
  };
}
function writeSearchUrl(tab: Tab, filters: Filters, sort: SearchSort) {
  const url = new URL(window.location.href);
  if (url.searchParams.get("view") !== "search") return;
  clearSearchParams(url);
  if (tab !== "messages") url.searchParams.set("stype", tab);
  for (const key of ["from", "in", "with", "date", "on", "to"] as const)
    if (filters[key]) url.searchParams.set(key, filters[key]);
  const has = flagNames.filter(([key]) => filters[key]).map(([, name]) => name);
  if (has.length) url.searchParams.set("has", has.join(","));
  if (sort !== "score") url.searchParams.set("sort", sort);
  if (url.href !== window.location.href)
    window.history.replaceState(window.history.state, "", url);
}

const NOTHING = "Nothing turned up";
function NothingTurnedUp() {
  return (
    <div className="search-nothing" role="status">
      <h2>{NOTHING}</h2>
      <p>
        Not the results you expected? Give feedback. You may want to try using
        different keywords, checking for typos, or adjusting filters.
      </p>
    </div>
  );
}

export function SearchResults({
  workspace,
  query,
  actions,
  onOpenFile,
}: {
  workspace: Workspace;
  query: string;
  actions: SearchActions;
  onOpenFile(file: HostedFile): void;
}) {
  const [tab, setTab] = useState<Tab>(() => searchStateFromUrl().tab);
  const [page, setPage] = useState(1);
  const [filters, setFilters] = useState<Filters>(
    () => searchStateFromUrl().filters,
  );
  const [sort, setSort] = useState<SearchSort>(() => searchStateFromUrl().sort);
  useEffect(() => writeSearchUrl(tab, filters, sort), [tab, filters, sort]);
  useEffect(() => {
    const onPop = () => {
      if (new URLSearchParams(window.location.search).get("view") !== "search")
        return;
      const next = searchStateFromUrl();
      setTab(next.tab);
      setFilters(next.filters);
      setSort(next.sort);
    };
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);
  const [result, setResult] = useState<{
    matches: SearchMatch[];
    paging: SearchPaging;
  }>();
  const [dmResult, setDmResult] = useState<{
    matches: SearchMatch[];
    paging: SearchPaging;
  }>();
  const [files, setFiles] = useState<HostedFile[]>();
  const [error, setError] = useState("");
  const me = workspace.users.find((u) => u.id === workspace.userId);
  const today = workspace.worldTime + (me?.tz_offset ?? 0);
  // Exact matches only: the whole typed text as one phrase.
  const text =
    filters.exact && query.trim() && !query.includes('"')
      ? `"${query.trim()}"`
      : query;
  const messageQuery = [
    text,
    ...searchModifiers(filters, "messages", today),
  ].join(" ");
  const dmQuery = [text, ...searchModifiers(filters, "dms", today)].join(" ");
  const fileQuery = [query, ...searchModifiers(filters, "files", today)].join(
    " ",
  );
  useEffect(() => {
    setPage(1);
  }, [query, messageQuery, sort, tab]);
  useEffect(() => {
    const abort = new AbortController();
    setError("");
    setResult(undefined);
    searchMessages(
      messageQuery,
      tab === "messages" ? page : 1,
      20,
      abort.signal,
      sort,
    ).then(setResult, (reason: unknown) => {
      if (!abort.signal.aborted)
        setError(
          reason instanceof Error ? reason.message : "Search unavailable.",
        );
    });
    return () => abort.abort();
  }, [messageQuery, page, sort, tab]);
  useEffect(() => {
    const abort = new AbortController();
    setDmResult(undefined);
    searchMessages(
      dmQuery,
      tab === "dms" ? page : 1,
      20,
      abort.signal,
      sort,
    ).then(setDmResult, (reason: unknown) => {
      if (!abort.signal.aborted)
        setError(
          reason instanceof Error ? reason.message : "Search unavailable.",
        );
    });
    return () => abort.abort();
  }, [dmQuery, page, sort, tab]);
  useEffect(() => {
    const abort = new AbortController();
    setFiles(undefined);
    if (!fileQuery.trim()) {
      setFiles([]);
      return;
    }
    searchFiles(fileQuery, abort.signal).then(setFiles, () => {});
    return () => abort.abort();
  }, [fileQuery]);
  const { userName, place, plain } = helpers(workspace);
  const { channels, people } = query.trim()
    ? matchDestinations(workspace, query)
    : { channels: [], people: [] };
  const counts: Record<Tab, number | undefined> = {
    messages: result?.paging.total,
    dms: dmResult?.paging.total,
    files: files?.length,
    channels: channels.length,
    people: people.length,
    canvases: 0,
  };
  const shownMessages = tab === "dms" ? dmResult : result;
  const count = counts[tab];
  return (
    <section className="people-view search-results" aria-label="Search results">
      <header>
        <h1>Results for: {query}</h1>
      </header>
      <div className="search-filters" role="toolbar" aria-label="Filter by">
        <span className="search-filter-label">Filter by</span>
        <FilterSources tab={tab} setTab={setTab} counts={counts} />
        {tab === "messages" || tab === "dms" || tab === "files" ? (
          <FilterBar
            workspace={workspace}
            tab={tab}
            filters={filters}
            setFilters={setFilters}
          />
        ) : null}
        {tab === "messages" || tab === "dms" ? (
          <SortMenu sort={sort} setSort={setSort} />
        ) : null}
      </div>
      {count !== undefined && !error ? (
        <p className="search-total">
          {count} {count === 1 ? "result" : "results"}
        </p>
      ) : null}
      {tab === "messages" || tab === "dms" ? (
        error ? (
          <p role="alert">{error}</p>
        ) : !shownMessages ? (
          <p role="status">Searching…</p>
        ) : !shownMessages.matches.length ? (
          <NothingTurnedUp />
        ) : (
          <>
            <ul
              className="activity-list"
              aria-label={`${tab === "dms" ? "DM" : "Message"} results, page ${shownMessages.paging.page} of ${shownMessages.paging.pages}`}
            >
              {shownMessages.matches.map((m) => (
                <li key={`${m.channel}:${m.ts}`}>
                  <button
                    className="activity-item"
                    aria-label={`${userName(m.user)} in ${place(workspace.channels.find((c) => c.id === m.channel))}${m.thread_ts ? " (thread reply)" : ""}: ${plain(m.text, m.blocks)}`}
                    onClick={() => actions.onOpenMessage(m)}
                  >
                    <span className="activity-kind">
                      {place(
                        workspace.channels.find((c) => c.id === m.channel),
                      )}
                      {m.thread_ts ? " · thread reply" : ""}
                    </span>
                    <strong>{userName(m.user)}</strong>
                    <span className="activity-text">
                      {plain(m.text, m.blocks)}
                    </span>
                    <time>
                      {timeFormat.format(
                        new Date(Number(m.ts.split(".")[0]) * 1000),
                      )}
                    </time>
                  </button>
                </li>
              ))}
            </ul>
            <nav className="search-paging" aria-label="Result pages">
              <button disabled={page <= 1} onClick={() => setPage(page - 1)}>
                Previous
              </button>
              <span>
                Page {shownMessages.paging.page} of {shownMessages.paging.pages}
              </span>
              <button
                disabled={page >= shownMessages.paging.pages}
                onClick={() => setPage(page + 1)}
              >
                Next
              </button>
            </nav>
          </>
        )
      ) : tab === "files" ? (
        !files ? (
          <p role="status">Searching…</p>
        ) : !files.length ? (
          <NothingTurnedUp />
        ) : (
          <ul className="activity-list" aria-label="File results">
            {files.map((file) => (
              <li key={file.id}>
                <button
                  className="activity-item"
                  onClick={() => onOpenFile(file)}
                >
                  <span className="activity-kind">
                    {file.pretty_type} ·{" "}
                    {place(
                      workspace.channels.find(
                        (c) => c.id === file.shares[0]?.channel,
                      ),
                    )}
                  </span>
                  <strong>{file.title || file.name}</strong>
                  <span className="activity-text">
                    Shared by {userName(file.user)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )
      ) : tab === "canvases" ? (
        <NothingTurnedUp />
      ) : tab === "channels" ? (
        !channels.length ? (
          <NothingTurnedUp />
        ) : (
          <ul className="activity-list" aria-label="Channel results">
            {channels.map((c) => (
              <li key={c.id}>
                <button
                  className="activity-item"
                  onClick={() => actions.onOpenChannel(c)}
                >
                  <strong>
                    {c.is_private ? "🔒 " : "#"}
                    {c.name}
                  </strong>
                  <span className="activity-text">
                    {c.num_members} members{c.is_member ? " · Joined" : ""}
                    {c.is_archived ? " · Archived" : ""}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )
      ) : !people.length ? (
        <NothingTurnedUp />
      ) : (
        <ul className="activity-list" aria-label="People results">
          {people.map((u) => (
            <li key={u.id}>
              <button
                className="activity-item"
                onClick={() => actions.onOpenPerson(u.id)}
              >
                <strong>{u.real_name}</strong>
                <span className="activity-text">
                  @{u.display_name || u.name}
                  {u.is_bot ? " · App" : ""}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

// B7 (SF1/SF3): the unified Search dialog, opened by the top-bar search and ⌘K.
// Empty query: chips, Recent places, Show search history. Typing: matching
// conversations, then "Search for: <q>" (runs the full search).
const HISTORY_LIMIT = 20;
function historyKey(userId: string) {
  return `chatter:search-history:${userId}`;
}
function loadHistory(userId: string): string[] {
  try {
    const parsed: unknown = JSON.parse(
      localStorage.getItem(historyKey(userId)) ?? "[]",
    );
    return Array.isArray(parsed)
      ? parsed.filter((item): item is string => typeof item === "string")
      : [];
  } catch {
    return [];
  }
}
function remember(userId: string, query: string) {
  try {
    localStorage.setItem(
      historyKey(userId),
      JSON.stringify(
        [query, ...loadHistory(userId).filter((q) => q !== query)].slice(
          0,
          HISTORY_LIMIT,
        ),
      ),
    );
  } catch {
    // Storage unavailable: no history.
  }
}

type Chip =
  | "here"
  | "fromMe"
  | "includesMe"
  | "hasLink"
  | "threads"
  | "activity"
  | "week";
const inserters: [string, string][] = [
  ["From someone", "from:"],
  ["Includes someone", "with:"],
  ["In channel", "in:"],
  ["Message has", "has:"],
  ["Message is", "is:"],
  ["Date", "on:"],
];

export function SearchDialog({
  workspace,
  initial,
  context,
  onClose,
  actions,
  onSearch,
}: {
  workspace: Workspace;
  initial: string;
  /** The open conversation, for the "In this channel" / "In this DM" chip. */
  context?: Channel;
  onClose(): void;
  actions: SearchActions;
  /** Runs the full search; params are the results view's URL filters. */
  onSearch(query: string, params: Record<string, string>): void;
}) {
  const [query, setQuery] = useState(initial);
  const [chips, setChips] = useState<Set<Chip>>(new Set());
  const [showFilters, setShowFilters] = useState(true);
  const [showHistory, setShowHistory] = useState(false);
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const more = useMenu();
  const { place } = helpers(workspace);
  const trimmed = query.trim();
  function search(text: string) {
    const params: Record<string, string> = {};
    const has: string[] = [];
    if (chips.has("here") && context) params.in = context.id;
    if (chips.has("fromMe")) params.from = workspace.userId;
    if (chips.has("includesMe")) has.push("me");
    if (chips.has("activity")) has.push("activity");
    if (chips.has("hasLink")) has.push("link");
    if (chips.has("threads")) has.push("threads");
    if (chips.has("week")) params.date = "week";
    if (has.length) params.has = has.join(",");
    if (text) remember(workspace.userId, text);
    onSearch(text, params);
  }
  const items = useMemo(() => {
    const nameOf = (id: string) =>
      personName(workspace.users.find((u) => u.id === id)) || id;
    const destination = (c: Channel): { label: string; secondary?: string } => {
      if (!c.is_im && !c.is_mpim) return { label: place(c) };
      const others = (c.members ?? []).filter((m) => m !== workspace.userId);
      if (c.is_mpim)
        return {
          label:
            c.group_display_name || others.map(nameOf).join(", ") || "yourself",
          secondary: "Group Direct Message",
        };
      const id = others[0] ?? workspace.userId;
      return {
        label: `${nameOf(id)}${id === workspace.userId ? " (you)" : ""}`,
        secondary: "Direct Message",
      };
    };
    type Item = { key: string; label: string; secondary?: string; run(): void };
    if (showHistory && !trimmed)
      return loadHistory(workspace.userId).map(
        (q): Item => ({ key: `h:${q}`, label: q, run: () => search(q) }),
      );
    if (!trimmed) {
      const recent = workspace.recentChannels
        .map((id) => workspace.channels.find((c) => c.id === id))
        .filter((c): c is Channel => Boolean(c));
      return recent.slice(0, 8).map(
        (c): Item => ({
          key: c.id,
          ...destination(c),
          run: () => actions.onOpenChannel(c),
        }),
      );
    }
    const { channels, people } = matchDestinations(workspace, query);
    return [
      ...channels.map(
        (c): Item => ({
          key: c.id,
          label: `#${c.name}`,
          secondary: c.is_member ? undefined : "Channel",
          run: () => actions.onOpenChannel(c),
        }),
      ),
      ...people.map(
        (u): Item => ({
          key: u.id,
          label: `${personName(u) || u.name}${u.id === workspace.userId ? " (you)" : ""}`,
          secondary: "Direct Message",
          run: () => actions.onOpenPerson(u.id),
        }),
      ),
    ]
      .slice(0, 8)
      .concat({
        key: "search",
        label: `Search for: ${trimmed}`,
        run: () => search(trimmed),
      });
  }, [query, workspace, showHistory, chips, context]);
  useEffect(() => setActive(0), [query, showHistory]);
  function onKey(event: KeyboardEvent) {
    if (event.key === "Escape") {
      event.preventDefault();
      if (more.open) more.setOpen(false);
      else onClose();
    } else if (event.key === "ArrowDown") {
      event.preventDefault();
      setActive((i) => Math.min(items.length - 1, i + 1));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActive((i) => Math.max(0, i - 1));
    } else if (event.key === "Enter" && event.target === input.current) {
      event.preventDefault();
      if (items[active]) items[active].run();
      else if (chips.size) search(trimmed);
    }
  }
  const toggle = (chip: Chip) => {
    const next = new Set(chips);
    if (next.has(chip)) next.delete(chip);
    else next.add(chip);
    setChips(next);
    input.current?.focus();
  };
  const chipButtons: [Chip, string][] = [
    ...(context
      ? [
          [
            "here",
            context.is_im || context.is_mpim ? "In this DM" : "In this channel",
          ] as [Chip, string],
        ]
      : []),
    ["fromMe", "From me"],
    ["includesMe", "Includes me"],
    ["hasLink", "Has a link"],
    ["threads", "Threads only"],
    ["activity", "In Activity"],
    ["week", "Last 7 days"],
  ];
  const heading =
    showHistory && !trimmed
      ? "Recent searches"
      : !trimmed
        ? "Recent places"
        : "";
  return (
    <div className="switcher-backdrop" onMouseDown={onClose}>
      <div
        className="switcher search-dialog"
        role="dialog"
        aria-modal="true"
        aria-label="Search"
        onMouseDown={(event) => event.stopPropagation()}
        onKeyDown={onKey}
      >
        <div className="search-dialog-input">
          <Icon name="search" />
          <input
            ref={input}
            autoFocus
            role="combobox"
            aria-expanded="true"
            aria-controls="switcher-list"
            aria-activedescendant={
              items[active] ? `switcher-${active}` : undefined
            }
            aria-label="Query"
            placeholder="Search across people, channels, files, workflows, and more"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
          {query ? (
            <button
              type="button"
              className="search-clear"
              aria-label="Clear search"
              onClick={() => {
                setQuery("");
                input.current?.focus();
              }}
            >
              ×
            </button>
          ) : null}
        </div>
        {showFilters ? (
          <div
            className="search-chips"
            role="group"
            aria-label="Search filters"
          >
            {chipButtons.map(([chip, label]) => (
              <button
                key={chip}
                type="button"
                aria-pressed={chips.has(chip)}
                onClick={() => toggle(chip)}
              >
                {label}
              </button>
            ))}
            <div className="search-more" ref={more.root}>
              <button
                type="button"
                aria-haspopup="menu"
                aria-expanded={more.open}
                onClick={() => more.setOpen(!more.open)}
              >
                More filters ▾
              </button>
              {more.open ? (
                <ul role="menu" aria-label="More filters">
                  {inserters.map(([label, modifier]) => (
                    <li role="none" key={label}>
                      <button
                        role="menuitem"
                        type="button"
                        onClick={() => {
                          more.setOpen(false);
                          setQuery(
                            (q) =>
                              `${q}${q && !q.endsWith(" ") ? " " : ""}${modifier}`,
                          );
                          input.current?.focus();
                        }}
                      >
                        {label}{" "}
                        <span className="switcher-secondary">{modifier}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              ) : null}
            </div>
          </div>
        ) : null}
        {heading ? (
          <h2 className="search-dialog-heading" id="search-dialog-heading">
            {heading}
          </h2>
        ) : null}
        <ul
          id="switcher-list"
          role="listbox"
          aria-label={heading || "Suggestions"}
        >
          {items.map((item, index) => (
            <li
              key={item.key}
              id={`switcher-${index}`}
              role="option"
              aria-selected={index === active}
              className={`${index === active ? "is-active" : ""}${item.key === "search" ? " search-all" : ""}`}
              onMouseDown={(event) => {
                event.preventDefault();
                item.run();
              }}
            >
              {item.label}
              {item.secondary ? (
                <span className="switcher-secondary">{item.secondary}</span>
              ) : null}
            </li>
          ))}
          {!items.length ? (
            <li className="switcher-empty">
              {showHistory ? "No recent searches" : "No recent places"}
            </li>
          ) : null}
        </ul>
        <footer className="search-dialog-footer">
          <button type="button" onClick={() => setShowFilters(!showFilters)}>
            {showFilters ? "Hide filters" : "Show filters"}
          </button>
          {!trimmed ? (
            <button
              type="button"
              aria-pressed={showHistory}
              onClick={() => setShowHistory(!showHistory)}
            >
              {showHistory ? "Show recent places" : "Show search history"}
            </button>
          ) : null}
        </footer>
      </div>
    </div>
  );
}

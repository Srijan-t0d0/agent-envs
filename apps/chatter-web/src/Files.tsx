import { formatDateTime } from "./identity-display";
// Parity batch 6 (H2): the Files rail view. Left list of categories, search,
// type / person filters, sort and per-row More actions. Starred and Recently
// viewed are personal and kept in this browser (files have no star API).
import { useEffect, useMemo, useRef, useState } from "react";
import {
  deleteFile,
  listFiles,
  setSaved,
  setTodoKind,
  type HostedFile,
  type Workspace,
} from "./api";
import { formatSize } from "./Attachments";
import { Icon } from "./icons";
import { writeClipboard } from "./MessageMenu";
import "./files.css";
import "./files-view.css";

const dateFormat = {
  format: (date: Date) =>
    formatDateTime(date, { month: "short", day: "numeric", year: "numeric" }),
};

type Category = "all" | "recent" | "starred" | "canvases" | "huddles";
const categories: [Category, string][] = [
  ["all", "All files"],
  ["recent", "Recently viewed"],
  ["starred", "Starred"],
  ["canvases", "Canvases"],
  ["huddles", "From huddles"],
];
type FileType =
  | ""
  | "images"
  | "pdfs"
  | "documents"
  | "spreadsheets"
  | "presentations"
  | "text"
  | "other";
const types: [FileType, string][] = [
  ["", "All types"],
  ["images", "Images"],
  ["pdfs", "PDFs"],
  ["documents", "Documents"],
  ["spreadsheets", "Spreadsheets"],
  ["presentations", "Presentations"],
  ["text", "Text & code"],
  ["other", "Other"],
];
type Sort = "newest" | "oldest" | "name" | "size";
const sorts: [Sort, string][] = [
  ["newest", "Newest"],
  ["oldest", "Oldest"],
  ["name", "Name (A–Z)"],
  ["size", "Largest"],
];

export function fileType(file: HostedFile): Exclude<FileType, ""> {
  const ext = (file.filetype || file.name.split(".").pop() || "").toLowerCase();
  if (file.mimetype.startsWith("image/")) return "images";
  if (ext === "pdf" || file.mimetype === "application/pdf") return "pdfs";
  if (["doc", "docx", "odt", "rtf", "pages", "gdoc"].includes(ext))
    return "documents";
  if (["xls", "xlsx", "csv", "tsv", "ods", "numbers", "gsheet"].includes(ext))
    return "spreadsheets";
  if (["ppt", "pptx", "odp", "key", "gslides"].includes(ext))
    return "presentations";
  if (
    file.mimetype.startsWith("text/") ||
    [
      "txt",
      "text",
      "md",
      "markdown",
      "json",
      "js",
      "ts",
      "tsx",
      "py",
      "html",
      "css",
      "sh",
      "yaml",
      "yml",
      "xml",
      "sql",
      "log",
    ].includes(ext)
  )
    return "text";
  return "other";
}

function useStored(key: string): [string[], (next: string[]) => void] {
  const [value, setValue] = useState<string[]>(() => {
    try {
      const parsed: unknown = JSON.parse(localStorage.getItem(key) ?? "[]");
      return Array.isArray(parsed)
        ? parsed.filter((item): item is string => typeof item === "string")
        : [];
    } catch {
      return [];
    }
  });
  return [
    value,
    (next) => {
      setValue(next);
      try {
        localStorage.setItem(key, JSON.stringify(next));
      } catch {
        // Storage unavailable: keep the in-memory value.
      }
    },
  ];
}

function MoreMenu({
  items,
}: {
  items: { label: string; run(): void; danger?: boolean }[];
}) {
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
  return (
    <div
      className="files-more"
      ref={root}
      onKeyDown={(event) => {
        if (event.key === "Escape") setOpen(false);
      }}
    >
      <button
        type="button"
        aria-label="More actions"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        ⋮
      </button>
      {open ? (
        <ul role="menu" aria-label="File actions">
          {items.map((item) => (
            <li key={item.label} role="none">
              <button
                role="menuitem"
                type="button"
                className={item.danger ? "is-danger" : undefined}
                onClick={() => {
                  setOpen(false);
                  item.run();
                }}
              >
                {item.label}
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

// B7 (SF4): Slack's Filter menu (All / Created by you / Shared with you).
type Owner = "all" | "mine" | "shared";
const owners: [Owner, string][] = [
  ["all", "All"],
  ["mine", "Created by you"],
  ["shared", "Shared with you"],
];

function OwnerFilter({
  value,
  onChange,
}: {
  value: Owner;
  onChange(next: Owner): void;
}) {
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
  const label = owners.find(([key]) => key === value)?.[1];
  return (
    <div
      className="files-more files-owner"
      ref={root}
      onKeyDown={(event) => {
        if (event.key === "Escape") setOpen(false);
      }}
    >
      <button
        type="button"
        aria-label={`Filter ${label}`}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        Filter <strong>{label}</strong> ▾
      </button>
      {open ? (
        <ul role="menu" aria-label="Filter">
          {owners.map(([key, text]) => (
            <li key={key} role="none">
              <button
                role="menuitemradio"
                aria-checked={value === key}
                type="button"
                onClick={() => {
                  setOpen(false);
                  onChange(key);
                }}
              >
                {value === key ? "● " : "○ "}
                {text}
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

/** B7 (SF4): the file viewer (row click) and File details (More actions). */
function FileViewer({
  file,
  details,
  userName,
  place,
  onClose,
  onOpenConversation,
}: {
  file: HostedFile;
  details: boolean;
  userName(id: string): string;
  place(id?: string): string;
  onClose(): void;
  onOpenConversation(): void;
}) {
  const name = file.title || file.name;
  return (
    <div className="switcher-backdrop" onMouseDown={onClose}>
      <div
        className="file-viewer"
        role="dialog"
        aria-modal="true"
        aria-label={details ? "File details" : name}
        onMouseDown={(event) => event.stopPropagation()}
        onKeyDown={(event) => {
          if (event.key === "Escape") {
            event.preventDefault();
            onClose();
          }
        }}
      >
        <header>
          <h2>{details ? "File details" : name}</h2>
          <button type="button" aria-label="Close" autoFocus onClick={onClose}>
            ×
          </button>
        </header>
        {details ? null : file.thumb_360 ? (
          <img
            src={file.url_private}
            alt={name}
            className="file-viewer-preview"
          />
        ) : (
          <div className="file-icon" aria-hidden="true">
            {(file.filetype || "file").slice(0, 4).toUpperCase()}
          </div>
        )}
        <dl>
          <dt>Name</dt>
          <dd>{name}</dd>
          <dt>Type</dt>
          <dd>{file.pretty_type}</dd>
          <dt>Size</dt>
          <dd>{formatSize(file.size)}</dd>
          <dt>Shared by</dt>
          <dd>{userName(file.user)}</dd>
          <dt>Created</dt>
          <dd>{dateFormat.format(new Date(file.created * 1000))}</dd>
          {file.shares[0] ? (
            <>
              <dt>Shared in</dt>
              <dd>{place(file.shares[0].channel)}</dd>
            </>
          ) : null}
        </dl>
        <footer>
          <a href={file.url_private_download} download={file.name}>
            Download
          </a>
          {file.shares[0] ? (
            <button type="button" onClick={onOpenConversation}>
              Open in conversation
            </button>
          ) : null}
        </footer>
      </div>
    </div>
  );
}

export function FilesView({
  workspace,
  onOpen,
}: {
  workspace: Workspace;
  onOpen(file: HostedFile): void;
}) {
  const [files, setFiles] = useState<HostedFile[]>();
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState<Category>("all");
  const [type, setType] = useState<FileType>("");
  const [from, setFrom] = useState("");
  const [sort, setSort] = useState<Sort>("newest");
  const [confirming, setConfirming] = useState<string | null>(null);
  const [owner, setOwner] = useState<Owner>("all");
  const [viewing, setViewing] = useState<{
    file: HostedFile;
    details: boolean;
  } | null>(null);
  const [starred, setStarred] = useStored(
    `chatter:files:starred:${workspace.userId}`,
  );
  const [recent, setRecent] = useStored(
    `chatter:files:recent:${workspace.userId}`,
  );
  useEffect(() => {
    const abort = new AbortController();
    listFiles(abort.signal).then(
      (value) => {
        setFiles(value);
        setError("");
      },
      (reason: unknown) => {
        if (!abort.signal.aborted)
          setError(
            reason instanceof Error ? reason.message : "Files unavailable.",
          );
      },
    );
    return () => abort.abort();
  }, [refresh]);
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(""), 5000);
    return () => clearTimeout(timer);
  }, [notice]);
  const userName = (id: string) => {
    const user = workspace.users.find((item) => item.id === id);
    return user?.display_name || user?.real_name || user?.name || id;
  };
  const place = (id?: string) => {
    const channel = workspace.channels.find((item) => item.id === id);
    if (!channel) return "";
    if (channel.is_im || channel.is_mpim)
      return (
        (channel.members ?? [])
          .filter((m) => m !== workspace.userId)
          .map(userName)
          .join(", ") || "yourself"
      );
    return `#${channel.name}`;
  };
  const uploaders = useMemo(
    () => [...new Set((files ?? []).map((file) => file.user))],
    [files],
  );
  const shown = useMemo(() => {
    const needle = query.trim().toLowerCase();
    let rows = (files ?? []).filter(
      (file) =>
        (!needle ||
          `${file.name} ${file.title}`.toLowerCase().includes(needle)) &&
        (!type || fileType(file) === type) &&
        (!from || file.user === from) &&
        (owner === "all" ||
          (owner === "mine") === (file.user === workspace.userId)),
    );
    if (category === "starred")
      rows = rows.filter((file) => starred.includes(file.id));
    if (category === "canvases" || category === "huddles") rows = [];
    if (category === "recent")
      return rows
        .filter((file) => recent.includes(file.id))
        .sort((a, b) => recent.indexOf(a.id) - recent.indexOf(b.id));
    return [...rows].sort((a, b) =>
      sort === "oldest"
        ? a.created - b.created
        : sort === "name"
          ? (a.title || a.name).localeCompare(b.title || b.name)
          : sort === "size"
            ? b.size - a.size
            : b.created - a.created,
    );
  }, [files, query, type, from, owner, sort, category, starred, recent]);
  function open(file: HostedFile) {
    setRecent([file.id, ...recent.filter((id) => id !== file.id)].slice(0, 50));
    onOpen(file);
  }
  function view(file: HostedFile, details = false) {
    setRecent([file.id, ...recent.filter((id) => id !== file.id)].slice(0, 50));
    setViewing({ file, details });
  }
  /** Files are saved through the message that shared them. */
  async function save(file: HostedFile, todo: boolean) {
    const share = file.shares[0];
    if (!share) {
      setNotice("This file isn’t shared in a conversation.");
      return;
    }
    try {
      await setSaved(share.channel, share.ts, true);
      await setTodoKind(share.channel, share.ts, todo);
      window.dispatchEvent(new CustomEvent("chatter:saved"));
      setNotice(todo ? "Added to To-dos." : "Added to Saved.");
    } catch (reason) {
      setNotice(
        reason instanceof Error ? reason.message : "Could not save the file.",
      );
    }
  }
  async function remove(file: HostedFile) {
    setConfirming(null);
    try {
      await deleteFile(file.id);
      setNotice(`Deleted ${file.title || file.name}.`);
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : "Could not delete the file.",
      );
    }
    setRefresh((value) => value + 1);
  }
  const empty =
    category === "canvases"
      ? "No canvases yet. Canvases aren’t available in this workspace."
      : category === "huddles"
        ? "No files from huddles. Huddles aren’t available in this workspace."
        : category === "starred" && !starred.length
          ? "No starred files. Use More actions › Star file."
          : category === "recent" && !recent.length
            ? "Files you open from here appear in Recently viewed."
            : files?.length
              ? "No files match your filters."
              : "No files yet.";
  return (
    <section className="files-view files-browser" aria-label="Files">
      <nav className="files-categories" aria-label="File categories">
        <h1>
          <Icon name="files" /> Files
        </h1>
        <ul>
          {categories.map(([value, label]) => (
            <li key={value}>
              <button
                type="button"
                aria-current={category === value ? "page" : undefined}
                onClick={() => setCategory(value)}
              >
                {label}
                {value === "starred" && starred.length ? (
                  <span className="files-count">{starred.length}</span>
                ) : null}
              </button>
            </li>
          ))}
        </ul>
      </nav>
      <div className="files-main">
        <header className="files-header">
          <h2>{categories.find(([value]) => value === category)?.[1]}</h2>
          <input
            type="search"
            aria-label="Filter files by name"
            placeholder="Search files by name"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
        </header>
        <div className="files-filters" role="toolbar" aria-label="File filters">
          <OwnerFilter value={owner} onChange={setOwner} />
          <select
            aria-label="File type"
            value={type}
            onChange={(event) => setType(event.target.value as FileType)}
          >
            {types.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
          <select
            aria-label="From"
            value={from}
            onChange={(event) => setFrom(event.target.value)}
          >
            <option value="">From anyone</option>
            {uploaders.map((id) => (
              <option key={id} value={id}>
                {id === workspace.userId ? "You" : userName(id)}
              </option>
            ))}
          </select>
          <select
            aria-label="Sort files"
            value={sort}
            onChange={(event) => setSort(event.target.value as Sort)}
            disabled={category === "recent"}
          >
            {sorts.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
          {type || from || query || owner !== "all" ? (
            <button
              type="button"
              onClick={() => {
                setType("");
                setFrom("");
                setQuery("");
                setOwner("all");
              }}
            >
              Clear filters
            </button>
          ) : null}
        </div>
        {notice ? (
          <p role="status" className="files-notice">
            {notice}
          </p>
        ) : null}
        {error ? (
          <p role="alert">{error}</p>
        ) : !files ? (
          <p role="status">Loading files…</p>
        ) : !shown.length ? (
          <p className="files-empty">{empty}</p>
        ) : (
          <ul
            className="files-list"
            aria-label={`${categories.find(([value]) => value === category)?.[1]} list`}
          >
            {shown.map((file) => {
              const isStarred = starred.includes(file.id);
              const name = file.title || file.name;
              return (
                <li key={file.id} className="files-item">
                  <button
                    type="button"
                    className="files-row"
                    aria-label={`${name}, shared by ${userName(file.user)}${place(file.shares[0]?.channel) ? ` in ${place(file.shares[0]?.channel)}` : ""}`}
                    onClick={() => view(file)}
                  >
                    {file.thumb_360 ? (
                      <img
                        src={file.thumb_360}
                        alt=""
                        className="files-thumb"
                      />
                    ) : (
                      <span className="file-icon small" aria-hidden="true">
                        {(file.filetype || "file").slice(0, 4).toUpperCase()}
                      </span>
                    )}
                    <span className="files-row-main">
                      <span className="file-name">
                        {isStarred ? "★ " : ""}
                        {name}
                      </span>
                      <span className="file-meta">
                        {userName(file.user)} · {place(file.shares[0]?.channel)}{" "}
                        · {dateFormat.format(new Date(file.created * 1000))} ·{" "}
                        {formatSize(file.size)}
                      </span>
                    </span>
                  </button>
                  <MoreMenu
                    items={[
                      {
                        label: "Add to saved",
                        run: () => void save(file, false),
                      },
                      { label: "Add to-do", run: () => void save(file, true) },
                      {
                        label: "View file details",
                        run: () => view(file, true),
                      },
                      { label: "Open in conversation", run: () => open(file) },
                      {
                        label: "Download",
                        run: () =>
                          window.open(
                            file.url_private_download,
                            "_blank",
                            "noopener",
                          ),
                      },
                      {
                        label: "Copy link to file",
                        run: () =>
                          void writeClipboard(
                            new URL(file.url_private, window.location.href)
                              .href,
                          ).then(
                            () => setNotice("Link copied to clipboard."),
                            () => setNotice("Could not copy the link."),
                          ),
                      },
                      {
                        label: isStarred ? "Unstar file" : "Star file",
                        run: () =>
                          setStarred(
                            isStarred
                              ? starred.filter((id) => id !== file.id)
                              : [file.id, ...starred],
                          ),
                      },
                      ...(file.user === workspace.userId
                        ? [
                            {
                              label: "Delete file…",
                              danger: true,
                              run: () => setConfirming(file.id),
                            },
                          ]
                        : []),
                    ]}
                  />
                  {confirming === file.id ? (
                    <div
                      className="files-confirm"
                      role="alertdialog"
                      aria-label={`Delete ${name}?`}
                    >
                      <span>Delete “{name}”? This can’t be undone.</span>
                      <button
                        type="button"
                        className="is-danger"
                        onClick={() => void remove(file)}
                      >
                        Delete
                      </button>
                      <button type="button" onClick={() => setConfirming(null)}>
                        Cancel
                      </button>
                    </div>
                  ) : null}
                </li>
              );
            })}
          </ul>
        )}
      </div>
      {viewing ? (
        <FileViewer
          file={viewing.file}
          details={viewing.details}
          userName={userName}
          place={place}
          onClose={() => setViewing(null)}
          onOpenConversation={() => {
            const file = viewing.file;
            setViewing(null);
            open(file);
          }}
        />
      ) : null}
    </section>
  );
}

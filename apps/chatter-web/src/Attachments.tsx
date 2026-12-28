import { useEffect, useMemo, useRef, useState } from "react";
import { formatDateTime } from "./identity-display";
import {
  deleteFile,
  listFiles,
  uploadSnippet,
  type Channel,
  type ChatFile,
  type HostedFile,
  type Workspace,
} from "./api";
import { RichEditor } from "./RichEditor";
import type { RichBlocks } from "./rich-text";
import { Icon } from "./icons";
import type { KeyboardEvent as ReactKeyboardEvent } from "react";
import "./files.css";

export type PendingFile = {
  localId: string;
  name: string;
  size: number;
  status: "uploading" | "ready" | "error";
  file?: HostedFile;
  error?: string;
};

export function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

const SNIPPET_TYPES: [string, string][] = [
  ["Auto Detect Type", "txt"],
  ["Plain Text", "txt"],
  ["Markdown", "md"],
  ["JavaScript", "js"],
  ["TypeScript", "ts"],
  ["Python", "py"],
  ["JSON", "json"],
  ["HTML", "html"],
  ["CSS", "css"],
  ["Shell", "sh"],
  ["SQL", "sql"],
  ["YAML", "yaml"],
];
/** B6 (CO5): the "Attach a file" dialog's categories. */
const FILE_CATEGORIES: [string, (file: HostedFile) => boolean][] = [
  ["All Files", () => true],
  ["Canvases", () => false],
  ["Surfaces", () => false],
  ["PDFs", (f) => f.filetype === "pdf" || f.mimetype === "application/pdf"],
  [
    "Documents",
    (f) =>
      /^(txt|text|md|markdown|doc|docx|rtf|odt|post)$/.test(f.filetype) ||
      f.mimetype.startsWith("text/"),
  ],
  ["Spreadsheets", (f) => /^(csv|xls|xlsx|ods|tsv)$/.test(f.filetype)],
  ["Presentations", (f) => /^(ppt|pptx|key|odp)$/.test(f.filetype)],
  ["Images", (f) => f.mimetype.startsWith("image/")],
];

/**
 * Composer "+" (Attach) menu, as in Slack: Files (dialog "Attach a file"),
 * Text snippet (dialog "Create snippet"), Upload from your computer, and
 * Slack's paid/integration items shown as unavailable. The composer sends
 * "chatter:attach" ("upload" | "snippet") for ⌘O and ⇧⌘Enter.
 */
export function AttachButton({
  disabled,
  onFiles,
  channels,
  channelId,
  threadTs,
  currentUserId,
}: {
  disabled?: boolean;
  onFiles(files: File[]): void;
  /** Conversations offered in the snippet's "Share with:". */
  channels?: Channel[];
  channelId?: string;
  threadTs?: string;
  currentUserId?: string;
}) {
  const input = useRef<HTMLInputElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const root = useRef<HTMLSpanElement>(null);
  const snippet = useRef<HTMLDialogElement>(null);
  const picker = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);
  const close = (refocus = true) => {
    setOpen(false);
    if (refocus) button.current?.focus();
  };
  useEffect(() => {
    if (!open) return;
    root.current
      ?.querySelector<HTMLButtonElement>('[role="menuitem"]:not(:disabled)')
      ?.focus();
    const dismiss = (event: PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) close(false);
    };
    document.addEventListener("pointerdown", dismiss);
    return () => document.removeEventListener("pointerdown", dismiss);
  }, [open]);
  useEffect(() => {
    if (disabled) close(false);
  }, [disabled]);
  const upload = () => {
    close(false);
    input.current?.click();
  };
  const openSnippet = () => {
    close(false);
    setSnippetOpen((n) => n + 1);
    snippet.current?.showModal();
  };
  const openFiles = () => {
    close(false);
    setFilesOpen((n) => n + 1);
    picker.current?.showModal();
  };
  const actions = useRef({ upload, openSnippet });
  actions.current = { upload, openSnippet };
  useEffect(() => {
    const editor = root.current?.closest(".rich-editor");
    if (!editor) return;
    const onAttach = (event: Event) => {
      if (disabled) return;
      const kind = (event as CustomEvent<string>).detail;
      if (kind === "upload") actions.current.upload();
      else if (kind === "snippet") actions.current.openSnippet();
    };
    editor.addEventListener("chatter:attach", onAttach);
    return () => editor.removeEventListener("chatter:attach", onAttach);
  }, [disabled]);
  const [snippetOpen, setSnippetOpen] = useState(0);
  const [filesOpen, setFilesOpen] = useState(0);
  const navigateMenu = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      close();
      return;
    }
    if (!["ArrowDown", "ArrowUp"].includes(event.key)) return;
    event.preventDefault();
    event.stopPropagation();
    const items = Array.from(
      event.currentTarget.querySelectorAll<HTMLButtonElement>(
        ':scope > [role="menuitem"]:not(:disabled)',
      ),
    );
    const index = items.indexOf(document.activeElement as HTMLButtonElement);
    items[
      (index + (event.key === "ArrowDown" ? 1 : -1) + items.length) %
        items.length
    ]?.focus();
  };
  return (
    <span className="attach-control" ref={root}>
      <button
        ref={button}
        type="button"
        className="attach-button"
        aria-label="Attach"
        title="Attach"
        aria-haspopup="menu"
        aria-expanded={open}
        disabled={disabled}
        onClick={() => (open ? close() : setOpen(true))}
      >
        +
      </button>
      {open ? (
        <div
          className="attach-menu"
          role="menu"
          aria-label="Attach"
          onKeyDown={navigateMenu}
        >
          <button
            type="button"
            role="menuitem"
            aria-haspopup="dialog"
            onClick={openFiles}
          >
            Files{" "}
            <span className="attach-badge" aria-hidden="true">
              New
            </span>
          </button>
          <button
            type="button"
            role="menuitem"
            disabled
            aria-label="List (not available)"
            title="Lists need a paid plan"
          >
            List
          </button>
          <button
            type="button"
            role="menuitem"
            disabled
            aria-label="Enable GIFs for your team (not available)"
            title="GIFs are not available in Chatter"
          >
            Enable GIFs for your team
          </button>
          <button
            type="button"
            role="menuitem"
            aria-haspopup="dialog"
            aria-keyshortcuts="Meta+Shift+Enter"
            onClick={openSnippet}
          >
            Text snippet{" "}
            <span className="attach-hint" aria-hidden="true">
              ⌘⇧Enter
            </span>
          </button>
          <button
            type="button"
            role="menuitem"
            disabled
            aria-label="Workflow (not available)"
            title="Workflows are not available in Chatter"
          >
            Workflow
          </button>
          <button
            type="button"
            role="menuitem"
            aria-keyshortcuts="Meta+O"
            onClick={upload}
          >
            Upload from your computer
          </button>
        </div>
      ) : null}
      <input
        ref={input}
        type="file"
        multiple
        hidden
        aria-label="Choose files to attach"
        onChange={(event) => {
          const files = Array.from(event.target.files ?? []);
          event.target.value = "";
          if (files.length) onFiles(files);
        }}
      />
      <dialog
        ref={picker}
        className="snippet-dialog attach-files-dialog"
        aria-label="Attach a file"
        onCancel={(event) => event.stopPropagation()}
        onKeyDown={(event) => {
          if (event.key === "Escape") event.stopPropagation();
        }}
        onClose={() => button.current?.focus()}
      >
        {filesOpen ? (
          <FilePicker
            key={filesOpen}
            currentUserId={currentUserId}
            onClose={() => picker.current?.close()}
            onUpload={() => {
              picker.current?.close();
              input.current?.click();
            }}
            onInsert={(files) => {
              picker.current?.close();
              onFiles(files);
            }}
          />
        ) : null}
      </dialog>
      <dialog
        ref={snippet}
        className="snippet-dialog"
        aria-label="Create snippet"
        onCancel={(event) => event.stopPropagation()}
        onKeyDown={(event) => {
          if (event.key === "Escape") event.stopPropagation();
        }}
        onClose={() => button.current?.focus()}
      >
        {snippetOpen ? (
          <SnippetForm
            key={snippetOpen}
            channels={channels}
            channelId={channelId}
            threadTs={threadTs}
            onClose={() => snippet.current?.close()}
          />
        ) : null}
      </dialog>
    </span>
  );
}

/** B6 (CO3): Slack's "Create snippet" dialog; the snippet is shared at once. */
function SnippetForm({
  channels,
  channelId,
  threadTs,
  onClose,
}: {
  channels?: Channel[];
  channelId?: string;
  threadTs?: string;
  onClose(): void;
}) {
  const [title, setTitle] = useState("");
  const [type, setType] = useState(SNIPPET_TYPES[0][0]);
  const [content, setContent] = useState("");
  const [wrap, setWrap] = useState(false);
  const [message, setMessage] = useState("");
  const [messageBlocks, setMessageBlocks] = useState<RichBlocks | null>(null);
  const [share, setShare] = useState(Boolean(channelId));
  const [shareWith, setShareWith] = useState(channelId ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const targets = (channels ?? []).filter(
    (item) => item.is_member && !item.is_archived,
  );
  const label = (item: Channel) =>
    item.is_im || item.is_mpim
      ? item.group_display_name || item.name
      : `#${item.name}`;
  const create = async () => {
    if (!content.trim() || busy) return;
    const extension =
      SNIPPET_TYPES.find(([name]) => name === type)?.[1] ?? "txt";
    const base = title.trim() || "snippet";
    const name = /\.[a-z0-9]+$/i.test(base) ? base : `${base}.${extension}`;
    setBusy(true);
    setError("");
    try {
      await uploadSnippet(
        new File([content], name, { type: "text/plain" }),
        title.trim(),
        share && shareWith
          ? {
              channel: shareWith,
              comment: message,
              threadTs: shareWith === channelId ? threadTs : undefined,
            }
          : undefined,
      );
      onClose();
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "Couldn't create the snippet.",
      );
      setBusy(false);
    }
  };
  return (
    <div
      className="snippet-dialog-form"
      onKeyDown={(event) => {
        // Keep Enter inside the dialog from submitting the composer form.
        if (event.key === "Enter" && event.target instanceof HTMLInputElement)
          event.preventDefault();
      }}
    >
      <div className="snippet-dialog-head">
        <h2>Create snippet</h2>
        <button type="button" aria-label="Close" onClick={onClose}>
          ×
        </button>
      </div>
      <div className="snippet-row">
        <label>
          Title (optional)
          <input
            value={title}
            placeholder="snippet.txt"
            onChange={(event) => setTitle(event.target.value)}
          />
        </label>
        <label>
          Type
          <select
            value={type}
            onChange={(event) => setType(event.target.value)}
          >
            {SNIPPET_TYPES.map(([name]) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        </label>
      </div>
      <label>
        Content
        <textarea
          className="snippet-content"
          value={content}
          wrap={wrap ? "soft" : "off"}
          onChange={(event) => setContent(event.target.value)}
        />
      </label>
      <label className="snippet-check">
        <input
          type="checkbox"
          checked={wrap}
          onChange={(event) => setWrap(event.target.checked)}
        />{" "}
        Wrap
      </label>
      <RichEditor
        variant="edit"
        label="Add a message, if you'd like."
        placeholder="Add a message, if you'd like."
        text={message}
        blocks={messageBlocks}
        onChange={(text, blocks) => {
          setMessage(text);
          setMessageBlocks(blocks);
        }}
        channels={channels}
        disabled={busy}
      />
      <div className="snippet-row">
        <label className="snippet-check">
          <input
            type="checkbox"
            checked={share}
            onChange={(event) => setShare(event.target.checked)}
          />{" "}
          Share this file
        </label>
        <label>
          Share with:
          <select
            value={shareWith}
            disabled={!share}
            onChange={(event) => setShareWith(event.target.value)}
          >
            {!shareWith ? (
              <option value="">Choose a conversation</option>
            ) : null}
            {targets.map((item) => (
              <option key={item.id} value={item.id}>
                {label(item)}
              </option>
            ))}
          </select>
        </label>
      </div>
      {error ? <p role="alert">{error}</p> : null}
      <div className="snippet-dialog-actions">
        <button type="button" onClick={onClose}>
          Close
        </button>
        <button
          type="button"
          className="primary"
          disabled={!content.trim() || busy || (share && !shareWith)}
          onClick={() => void create()}
        >
          Create Snippet
        </button>
      </div>
    </div>
  );
}

/** B6 (CO5): Slack's "Attach a file" dialog over the files you can see. */
function FilePicker({
  currentUserId,
  onClose,
  onUpload,
  onInsert,
}: {
  currentUserId?: string;
  onClose(): void;
  onUpload(): void;
  onInsert(files: File[]): void;
}) {
  const [files, setFiles] = useState<HostedFile[]>();
  const [error, setError] = useState("");
  const [category, setCategory] = useState("All Files");
  const [owner, setOwner] = useState<
    "All" | "Shared with you" | "Created by you"
  >("All");
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<string>();
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const abort = new AbortController();
    listFiles(abort.signal).then(setFiles, (reason: unknown) => {
      if (!abort.signal.aborted)
        setError(
          reason instanceof Error ? reason.message : "Files unavailable.",
        );
    });
    return () => abort.abort();
  }, []);
  const inOwner = (file: HostedFile) =>
    owner === "All" ||
    (owner === "Created by you"
      ? file.user === currentUserId
      : file.user !== currentUserId);
  const needle = query.trim().toLowerCase();
  const test =
    FILE_CATEGORIES.find(([name]) => name === category)?.[1] ?? (() => true);
  const shown = (files ?? [])
    .filter(
      (file) =>
        inOwner(file) &&
        test(file) &&
        (!needle ||
          `${file.name} ${file.title}`.toLowerCase().includes(needle)),
    )
    .sort((a, b) => b.created - a.created);
  const insert = async () => {
    const file = files?.find((item) => item.id === selected);
    if (!file || busy) return;
    setBusy(true);
    setError("");
    try {
      const response = await fetch(file.url_private_download);
      if (!response.ok)
        throw new Error(`The file could not be read (${response.status}).`);
      onInsert([
        new File([await response.blob()], file.name, { type: file.mimetype }),
      ]);
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "The file could not be read.",
      );
      setBusy(false);
    }
  };
  return (
    <div className="snippet-dialog-form attach-files">
      <div className="snippet-dialog-head">
        <h2>Attach a file</h2>
        <button type="button" aria-label="Close" onClick={onClose}>
          ×
        </button>
      </div>
      <div className="attach-files-body">
        <div
          role="tablist"
          aria-label="File types"
          aria-orientation="vertical"
          className="attach-files-categories"
        >
          {FILE_CATEGORIES.map(([name, match]) => (
            <button
              key={name}
              type="button"
              role="tab"
              aria-selected={category === name}
              onClick={() => setCategory(name)}
            >
              {name}
              {name === "All Files"
                ? ""
                : ` ${(files ?? []).filter((file) => inOwner(file) && match(file)).length}`}
            </button>
          ))}
        </div>
        <div className="attach-files-main">
          <input
            type="search"
            role="combobox"
            aria-expanded="false"
            aria-label="Search files"
            placeholder="Search files"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
          <div
            role="radiogroup"
            aria-label="Filter files"
            className="attach-files-owner"
          >
            {(["All", "Shared with you", "Created by you"] as const).map(
              (value) => (
                <label key={value}>
                  <input
                    type="radio"
                    name="attach-files-owner"
                    checked={owner === value}
                    onChange={() => setOwner(value)}
                  />{" "}
                  {value}
                </label>
              ),
            )}
          </div>
          {error ? <p role="alert">{error}</p> : null}
          {!files && !error ? <p role="status">Loading files…</p> : null}
          {files && !shown.length ? (
            <p className="files-empty">No files found.</p>
          ) : null}
          {shown.length ? (
            <div
              role="listbox"
              aria-label="Files"
              className="attach-files-list"
            >
              {shown.map((file) => (
                <div
                  key={file.id}
                  role="option"
                  tabIndex={0}
                  aria-selected={selected === file.id}
                  onClick={() => setSelected(file.id)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" || event.key === " ") {
                      event.preventDefault();
                      setSelected(file.id);
                    }
                  }}
                >
                  <span className="file-name">{file.title || file.name}</span>
                  <span className="file-meta">
                    {" "}
                    — {file.pretty_type} · Created on{" "}
                    {dateFormat.format(new Date(file.created * 1000))}
                  </span>
                </div>
              ))}
            </div>
          ) : null}
        </div>
      </div>
      <div className="snippet-dialog-actions">
        <button
          type="button"
          className="attach-files-upload"
          onClick={onUpload}
        >
          Upload
        </button>
        <button type="button" onClick={onClose}>
          Cancel
        </button>
        <button
          type="button"
          className="primary"
          disabled={!selected || busy}
          onClick={() => void insert()}
        >
          Insert
        </button>
      </div>
    </div>
  );
}

export function PendingChips({
  items,
  onRemove,
}: {
  items: PendingFile[];
  onRemove(localId: string): void;
}) {
  if (!items.length) return null;
  return (
    <ul className="pending-files" aria-label="Attached files">
      {items.map((item) => (
        <li key={item.localId} className={`pending-file is-${item.status}`}>
          <span className="pending-file-name">{item.name}</span>
          <span className="pending-file-meta">
            {item.status === "uploading"
              ? "Uploading…"
              : item.status === "error"
                ? item.error || "Upload failed"
                : formatSize(item.size)}
          </span>
          <button
            type="button"
            aria-label={`Remove ${item.name}`}
            onClick={() => onRemove(item.localId)}
          >
            ×
          </button>
        </li>
      ))}
    </ul>
  );
}

function FileItem({
  file,
  currentUserId,
}: {
  file: ChatFile;
  currentUserId?: string;
}) {
  const [deleted, setDeleted] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  if (file.mode === "tombstone" || deleted)
    return <div className="file-tombstone">This file was deleted.</div>;
  const image = Boolean(file.thumb_360);
  return (
    <div
      className={`file-card${image ? " is-image" : ""}`}
      aria-label={`File ${file.name}`}
    >
      {image ? (
        <a href={file.url_private} target="_blank" rel="noreferrer">
          <img
            src={file.thumb_360}
            alt={file.title || file.name}
            className="file-preview"
          />
        </a>
      ) : (
        <div className="file-icon" aria-hidden="true">
          {(file.filetype || "file").slice(0, 4).toUpperCase()}
        </div>
      )}
      <div className="file-info">
        <span className="file-name">{file.title || file.name}</span>
        <span className="file-meta">
          {file.pretty_type} · {formatSize(file.size)}
        </span>
      </div>
      <div className="file-actions">
        <a
          href={file.url_private_download}
          download={file.name}
          aria-label={`Download ${file.name}`}
        >
          Download
        </a>
        {file.user === currentUserId ? (
          <button
            type="button"
            aria-label={`Delete file ${file.name}`}
            onClick={() => setConfirming(true)}
          >
            Delete
          </button>
        ) : null}
      </div>
      {confirming ? (
        <div
          className="lifecycle-confirm"
          role="alertdialog"
          aria-label="Delete file"
        >
          <p>Delete {file.name}? This can't be undone.</p>
          <button
            type="button"
            autoFocus
            disabled={busy}
            onClick={() => setConfirming(false)}
          >
            Cancel
          </button>{" "}
          <button
            type="button"
            disabled={busy}
            onClick={() => {
              setBusy(true);
              deleteFile(file.id).then(
                () => {
                  setDeleted(true);
                  setConfirming(false);
                },
                (reason: unknown) => {
                  setError(
                    reason instanceof Error ? reason.message : "Delete failed.",
                  );
                  setBusy(false);
                },
              );
            }}
          >
            Delete file
          </button>
          {error ? <p role="alert">{error}</p> : null}
        </div>
      ) : null}
    </div>
  );
}

export function MessageFiles({
  files,
  currentUserId,
}: {
  files: ChatFile[];
  currentUserId?: string;
}) {
  return (
    <div className="message-files">
      {files.map((file) => (
        <FileItem key={file.id} file={file} currentUserId={currentUserId} />
      ))}
    </div>
  );
}

const dateFormat = {
  format: (date: Date) =>
    formatDateTime(date, { month: "short", day: "numeric", year: "numeric" }),
};

export function FilesView({
  workspace,
  onOpen,
}: {
  workspace: Workspace;
  onOpen(file: HostedFile): void;
}) {
  const [files, setFiles] = useState<HostedFile[]>();
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  useEffect(() => {
    const abort = new AbortController();
    listFiles(abort.signal).then(setFiles, (reason: unknown) => {
      if (!abort.signal.aborted)
        setError(
          reason instanceof Error ? reason.message : "Files unavailable.",
        );
    });
    return () => abort.abort();
  }, []);
  const shown = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return (files ?? []).filter(
      (file) =>
        !needle || `${file.name} ${file.title}`.toLowerCase().includes(needle),
    );
  }, [files, query]);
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
  return (
    <section className="files-view" aria-label="Files">
      <header className="files-header">
        <h1>
          <Icon name="files" /> Files
        </h1>
        <input
          type="search"
          aria-label="Filter files by name"
          placeholder="Search files by name"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
      </header>
      {error ? (
        <p role="alert">{error}</p>
      ) : !files ? (
        <p role="status">Loading files…</p>
      ) : !shown.length ? (
        <p className="files-empty">
          {files.length ? "No files match your search." : "No files yet."}
        </p>
      ) : (
        <ul className="files-list">
          {shown.map((file) => (
            <li key={file.id}>
              <button
                type="button"
                className="files-row"
                onClick={() => onOpen(file)}
              >
                {file.thumb_360 ? (
                  <img src={file.thumb_360} alt="" className="files-thumb" />
                ) : (
                  <span className="file-icon small" aria-hidden="true">
                    {(file.filetype || "file").slice(0, 4).toUpperCase()}
                  </span>
                )}
                <span className="files-row-main">
                  <span className="file-name">{file.title || file.name}</span>
                  <span className="file-meta">
                    {userName(file.user)} · {place(file.shares[0]?.channel)} ·{" "}
                    {dateFormat.format(new Date(file.created * 1000))} ·{" "}
                    {formatSize(file.size)}
                  </span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

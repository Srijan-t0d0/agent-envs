// Parity2 B2 (KB1–KB5): Slack's global keyboard shortcuts and the rows the
// ⌘/ "Keyboard Shortcuts" panel lists. Message-level keys live in ChannelView.
import { useEffect, useRef } from "react";

export type ShortcutGroup = { title: string; rows: [string, string][] };

// Slack's groups and rows (key names as Slack shows them on macOS).
export const SHORTCUT_GROUPS: ShortcutGroup[] = [
  {
    title: "Basics",
    rows: [
      ["New message", "⇧ ⌘ K"],
      ["Jump to…", "⌘ K"],
      ["Edit last message (in empty text input)", "↑ or ⌘ ↑"],
      ["Unsend last message (in empty text input)", "⌘ Z"],
      ["Back in history", "⌘ ["],
      ["Forward in history", "⌘ ]"],
      ["Back in history", "⌘ ←"],
      ["Forward in history", "⌘ →"],
      ["Dismiss dialogs", "Esc"],
      ["Set a status", "⇧ ⌘ Y"],
    ],
  },
  {
    title: "Sidebar",
    rows: [["Resize (with focus on the resizer)", "← or →"]],
  },
  {
    title: "Navigation",
    rows: [
      ["Slackbot", "Ctrl 1"],
      ["Home", "Ctrl 2"],
      ["DMs", "Ctrl 3"],
      ["Activity", "Ctrl 4"],
      ["Files", "Ctrl 5"],
      ["To-dos", "Ctrl 6"],
      ["Agents & tools", "Ctrl 7"],
      ["Open More menu", "Ctrl 0"],
      ["All Unreads", "⌘ ⇧ A"],
      ["Move focus through messages", "↑ or ↓"],
      ["Move focus to the next section", "⌘ F6 or Ctrl ⌘ →"],
      ["Move focus to the previous section", "⇧ ⌘ F6 or Ctrl ⌘ ←"],
      ["Take action or “click” on selected element", "Enter"],
      ["Increase text size", "⌘ +"],
      ["Decrease text size", "⌘ -"],
      ["Scroll up", "↑ or PageUp"],
      ["Scroll down", "↓ or PageDown"],
      ["Scroll to previous day", "⇧ PageUp"],
      ["Scroll to next day", "⇧ PageDown"],
      ["Close or re-open right pane", "⌘ ."],
      ["Browse channels", "⇧ ⌘ L"],
      ["Directory", "⇧ ⌘ E"],
      ["Toggle full screen", "Ctrl ⌘ F"],
    ],
  },
  {
    title: "Messaging",
    rows: [
      ["Select text to beginning of current line", "⇧ ↑"],
      ["Select text to end of current line", "⇧ ↓"],
      ["Start a new line", "⇧ Enter"],
      ["React to last message (or message with focus)", "⇧ ⌘ \\"],
      ["Autocomplete @username", "@"],
      ["Autocomplete channel", "#"],
      ["Autocomplete emoji", ":"],
      ["Bold text", "⌘ B"],
      ["Italic text", "⌘ I"],
      ["Underline text", "⌘ U"],
      ["Strikethrough text", "⇧ ⌘ X"],
      ["Format text as code", "⇧ ⌘ C"],
      ["Format selection as bullet list", "⇧ ⌘ 8"],
      ["Format selection as numbered list", "⇧ ⌘ 7"],
      ["Format selection as quote", "⇧ ⌘ 9"],
      ["Format selection as code block", "⌥ ⇧ ⌘ C"],
    ],
  },
  {
    title: "Mark Messages Read and Unread",
    rows: [
      ["Mark all messages in current channel as read", "Esc"],
      ["Mark all messages as read", "⇧ Esc"],
      ["Mark a message as unread", "⌥ and click message"],
    ],
  },
  {
    title: "Channels & Direct Messages",
    rows: [
      ["Previous channel or DM", "⌥ ↑"],
      ["Next channel or DM", "⌥ ↓"],
      ["Previous unread channel or DM", "⌥ ⇧ ↑"],
      ["Next unread channel or DM", "⌥ ⇧ ↓"],
    ],
  },
  {
    title: "Activity",
    rows: [
      ["Focus on next item", "↓"],
      ["Focus on previous item", "↑"],
      ["Select next item", "⌥ ↓"],
      ["Select previous item", "⌥ ↑"],
      ["Open item details", "→ or Enter"],
      ["Focus back on item in list", "←"],
      ["Close item details", "⌘ . or Esc"],
      ["Mark item read", "U"],
      ["Clear item", "C"],
      ["Save item", "A"],
      ["Add reminder", "M"],
      ["Forward message", "F"],
    ],
  },
  {
    title: "Files and Snippets",
    rows: [
      ["Add a file", "⌘ O"],
      ["Create a snippet", "⇧ ⌘ Enter"],
    ],
  },
  {
    title: "When focused on a message",
    rows: [
      ["Edit (your own message)", "E"],
      ["Delete (your own message)", "Delete"],
      ["Add an emoji reaction", "R"],
      ["Open a thread", "→ or T"],
      ["Pin / unpin", "P"],
      ["Forward", "F"],
      ["Add / complete a to-do", "A"],
      ["Save / remove from Saved", "⌘ ⇧ S"],
      ["Mark as unread from this message", "U"],
      ["Remind me about this message", "M"],
      ["Copy a link to this message", "L"],
      ["Copy text from this message", "⌘ C"],
    ],
  },
  {
    title: "Channel Sections",
    rows: [["Collapse or expand all", "⌥ and click section"]],
  },
];

export type GlobalShortcutActions = {
  newMessage(): void;
  browseChannels(): void;
  directory(): void;
  setStatus(): void;
  toggleRightPane(): void;
  /** Ctrl 2…7: Home, DMs, Activity, Files, To-dos, Agents & tools. */
  railTab(index: number): void;
  markCurrentRead(): void;
  markAllRead(): void;
};

const editable = (target: EventTarget | null) =>
  target instanceof HTMLElement &&
  (target.isContentEditable ||
    /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName));
// A dialog, menu or popup owns Escape while it is open.
const overlayOpen = () =>
  Boolean(
    document.querySelector(
      'dialog[open], [role="dialog"], [role="alertdialog"], [role="menu"], [role="listbox"]',
    ),
  );

/** ⌥↑/⌥↓ (⇧ for unread only): move to the previous/next sidebar conversation. */
function stepConversation(step: -1 | 1, unreadOnly: boolean) {
  const seen = new Set<string>();
  const rows = [
    ...document.querySelectorAll<HTMLAnchorElement>(
      '.sidebar .channel-list a[href^="?channel="]',
    ),
  ].filter((row) => {
    const href = row.getAttribute("href")!;
    if (seen.has(href)) return false;
    seen.add(href);
    return true;
  });
  const at = rows.findIndex(
    (row) => row.getAttribute("aria-current") === "page",
  );
  for (let i = at + step; i >= 0 && i < rows.length; i += step) {
    if (!unreadOnly || rows[i].classList.contains("is-unread")) {
      rows[i].click();
      rows[i].focus();
      return;
    }
  }
}

export function useGlobalShortcuts(actions: GlobalShortcutActions) {
  const latest = useRef(actions);
  latest.current = actions;
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.isComposing) return;
      const a = latest.current;
      const key = event.key.toLowerCase();
      const cmd = event.metaKey || event.ctrlKey;
      const run = (action: () => void) => {
        event.preventDefault();
        action();
      };
      if (cmd && event.shiftKey && !event.altKey) {
        if (key === "k") return run(a.newMessage);
        if (key === "l") return run(a.browseChannels);
        if (key === "e") return run(a.directory);
        if (key === "y") return run(a.setStatus);
      }
      if (cmd && !event.shiftKey && !event.altKey) {
        if (event.key === "[" || event.code === "BracketLeft")
          return run(() => window.history.back());
        if (event.key === "]" || event.code === "BracketRight")
          return run(() => window.history.forward());
        if (event.key === "." || event.code === "Period")
          return run(a.toggleRightPane);
        if (event.metaKey && !editable(event.target)) {
          if (event.key === "ArrowLeft")
            return run(() => window.history.back());
          if (event.key === "ArrowRight")
            return run(() => window.history.forward());
        }
      }
      if (
        event.ctrlKey &&
        !event.metaKey &&
        !event.altKey &&
        !event.shiftKey &&
        /^Digit[2-7]$/.test(event.code)
      )
        return run(() => a.railTab(Number(event.code.slice(5)) - 2));
      if (
        event.altKey &&
        !cmd &&
        (event.key === "ArrowUp" || event.key === "ArrowDown")
      )
        return run(() =>
          stepConversation(event.key === "ArrowUp" ? -1 : 1, event.shiftKey),
        );
      if (event.key === "Escape" && !cmd && !event.altKey && !overlayOpen()) {
        if (event.shiftKey) a.markAllRead();
        else a.markCurrentRead();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
}

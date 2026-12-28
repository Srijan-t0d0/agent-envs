import {
  useEffect,
  useLayoutEffect,
  useId,
  useRef,
  useState,
  type ReactNode,
  type RefObject,
} from "react";
import { getMarkRange } from "@tiptap/core";
import { EditorContent, useEditor } from "@tiptap/react";
import StarterKit from "@tiptap/starter-kit";
import { EditorState, TextSelection } from "@tiptap/pm/state";
import { splitBlock } from "@tiptap/pm/commands";
import { closeHistory } from "@tiptap/pm/history";
import {
  emojiSkin,
  preferredSkinTone,
  recordRecentEmoji,
  searchEmoji,
} from "./emoji";
import { EmojiPicker } from "./EmojiPicker";
import {
  loadDetails,
  saveComposeDraft,
  type User,
  type Channel,
  type MessageLink,
} from "./api";
import {
  SLASH_COMMANDS,
  commandSource,
  parseSlash,
  runShortcut,
  runSlash,
  slashShortcuts,
} from "./SlashCommands";
import { RichMessage } from "./RichMessage";
import { Icon, Unavailable } from "./icons";
import { preferences } from "./identity-display";
import {
  RichRoot,
  Token,
  InlineCode,
  Quote,
  Pre,
  Metadata,
  SlackInput,
} from "./richExtensions";
import {
  esc,
  itemLabel,
  blockHtml,
  trimTrailingEmpty,
  fromDom,
  sanitize,
  emojiToken,
} from "./richHtml";
import {
  BROADCASTS,
  hasRichContent,
  plainText,
  safeHref,
  sameBlocks,
  type RichBlocks,
  type RichInline,
} from "./rich-text";
import "./rich-text.css";

type Props = {
  text: string;
  blocks?: RichBlocks | null;
  onChange(text: string, blocks: RichBlocks | null): void;
  label: string;
  placeholder?: string;
  disabled?: boolean;
  onSend?(): void;
  editorRef?: RefObject<HTMLDivElement | null>;
  autoFocus?: boolean;
  users?: User[];
  channels?: Channel[];
  currentUserId?: string;
  actions?: ReactNode;
  /** Replaces the unavailable Attach placeholder when files are supported. */
  attach?: ReactNode;
  children?: ReactNode;
  variant?: "compose" | "edit";
  describedBy?: string;
  messageLink?: MessageLink | null;
  onRemoveLinkPreview?(): void;
  /** The conversation this composer posts to: enables slash commands and
   * "Not in channel" mention annotations. */
  conversation?: Channel;
  /** ↑ in an empty composer edits your last message; true when handled. */
  onEditLast?(): boolean;
  /** Show "Manage drafts" (Save as draft) while the composer has text. */
  manageDrafts?: boolean;
};

export function RichEditor({
  text,
  blocks,
  onChange,
  label,
  placeholder,
  disabled = false,
  onSend,
  editorRef,
  autoFocus,
  users,
  channels,
  currentUserId,
  actions,
  attach,
  children,
  variant = "compose",
  describedBy,
  messageLink,
  onRemoveLinkPreview,
  conversation,
  onEditLast,
  manageDrafts,
}: Props) {
  const local = useRef<HTMLDivElement | null>(null);
  const didAutoFocus = useRef(false);
  const saved = useRef<{ from: number; to: number }>({ from: 1, to: 1 });
  const paragraphTrigger = useRef<HTMLButtonElement>(null);
  const paragraphMenu = useRef<HTMLDivElement>(null);
  const [menuPosition, setMenuPosition] = useState({
    left: 8,
    top: 8,
    maxHeight: 0,
  });
  const last = useRef<{ text: string; blocks: RichBlocks | null }>({
    text,
    blocks: blocks ?? null,
  });
  const current = useRef({
    onChange,
    onSend,
    users,
    channels,
    disabled,
    conversation,
    onEditLast,
  });
  current.current = {
    onChange,
    onSend,
    users,
    channels,
    disabled,
    conversation,
    onEditLast,
  };
  const dialog = useRef<HTMLDialogElement>(null);
  const linkInput = useRef<HTMLInputElement>(null);
  const urlInput = useRef<HTMLInputElement>(null);
  const editorContainer = useRef<HTMLDivElement>(null);
  const dialogTitle = useId();
  const [active, setActive] = useState<Record<string, boolean>>({});
  const [toolbar, setToolbar] = useState(true);
  const [paragraph, setParagraph] = useState("p");
  const [menu, setMenu] = useState<"paragraph" | "emoji" | "drafts" | null>(
    null,
  );
  const [linkText, setLinkText] = useState("");
  const [linkUrl, setLinkUrl] = useState("");
  const [linkError, setLinkError] = useState("");
  const linkRange = useRef<{ from: number; to: number }>({ from: 1, to: 1 });
  const linkOpen = useRef<() => void>(() => {});
  const shortcut = useRef<(event: KeyboardEvent) => boolean>(() => false);
  const typeaheadKey = useRef<(event: KeyboardEvent) => boolean>(() => false);
  const editorHandle = useRef<ReturnType<typeof useEditor>>(null);
  const [typeahead, setTypeahead] = useState<{
    trigger: string;
    query: string;
    from: number;
    to: number;
  } | null>(null);
  const [typeaheadIndex, setTypeaheadIndex] = useState(0);
  useEffect(() => setTypeaheadIndex(0), [typeahead?.trigger, typeahead?.query]);
  // Channel membership for "Not in channel" annotations, loaded when the
  // @ list first opens in a channel (DMs are not annotated).
  const [members, setMembers] = useState<{
    key: string;
    ids: Set<string>;
  } | null>(null);
  const memberKey =
    conversation && !conversation.is_im && !conversation.is_mpim
      ? `${conversation.id}:${conversation.num_members}`
      : "";
  const memberIds =
    memberKey && members?.key === memberKey ? members.ids : null;
  const wantMembers = typeahead?.trigger === "@" && !!memberKey && !memberIds;
  useEffect(() => {
    if (!wantMembers || !conversation) return;
    const controller = new AbortController();
    loadDetails(conversation.id, controller.signal)
      .then((details) =>
        setMembers({ key: memberKey, ids: new Set(details.members) }),
      )
      .catch(() => {});
    return () => controller.abort();
  }, [wantMembers, memberKey]);
  // Slash command feedback, "Only visible to you" as in Slack.
  const [slashNotice, setSlashNotice] = useState<{
    text: string;
    error: boolean;
  } | null>(null);
  const slashBusy = useRef(false);
  const slashRun = useRef<() => boolean>(() => false);
  useEffect(() => setSlashNotice(null), [conversation?.id]);
  const editorAttributes = (state: EditorState) => {
    let content = false;
    state.doc.descendants((node) => {
      if (
        node.type.name === "horizontalRule" ||
        (node.isText && !!node.text?.trim()) ||
        (node.type.name === "richToken" && !!node.attrs.label?.trim())
      )
        content = true;
    });
    return {
      class: "rich-editable",
      role: "textbox",
      "aria-label": label,
      "aria-multiline": "true",
      "aria-describedby": describedBy ?? "",
      "aria-disabled": String(disabled),
      "data-placeholder": placeholder ?? "",
      "data-empty": String(!content),
    };
  };

  const editor = useEditor({
    extensions: [
      StarterKit.configure({
        heading: { levels: [1, 2, 3] },
        blockquote: false,
        codeBlock: false,
        code: false,
        trailingNode: false,
        link: {
          openOnClick: false,
          autolink: false,
          linkOnPaste: false,
          isAllowedUri: (url) => safeHref(url),
        },
      }),
      RichRoot,
      Token.configure({ currentUserId }),
      InlineCode,
      Quote,
      Pre,
      Metadata,
      SlackInput,
    ],
    enableInputRules: ["bulletList", "orderedList", "slackInput"],
    content: blocks?.length
      ? blockHtml(blocks, users, channels, messageLink)
      : `<p>${esc(text).replace(/\n/g, "<br>")}</p>`,
    editable: !disabled,
    editorProps: {
      attributes: editorAttributes,
      transformPastedHTML: (html) =>
        sanitize(html, current.current.users, current.current.channels),
      handleKeyDown: (view, event) => {
        if (event.isComposing || event.keyCode === 229) return false;
        if (typeaheadKey.current(event)) return true;
        if (shortcut.current(event)) return true;
        // ⇧⌘Enter creates a text snippet, ⌘O adds a file.
        if (
          (event.metaKey || event.ctrlKey) &&
          !event.altKey &&
          ((event.shiftKey && event.key === "Enter") ||
            (!event.shiftKey && event.key.toLowerCase() === "o")) &&
          editorContainer.current?.querySelector(".attach-button")
        ) {
          event.preventDefault();
          editorContainer.current.dispatchEvent(
            new CustomEvent("chatter:attach", {
              detail: event.key === "Enter" ? "snippet" : "upload",
            }),
          );
          return true;
        }
        // ↑ in an empty composer edits your last message.
        if (
          event.key === "ArrowUp" &&
          !event.shiftKey &&
          !event.metaKey &&
          !event.ctrlKey &&
          !event.altKey &&
          current.current.onEditLast &&
          !hasRichContent(last.current.text, last.current.blocks) &&
          current.current.onEditLast()
        ) {
          event.preventDefault();
          return true;
        }
        // Preferences › Advanced "enter_behavior". Default: Enter
        // sends, Shift+Enter adds a line. "newline": Enter adds a line and
        // Cmd/Ctrl+Enter sends. Only composers that send are affected.
        const enterAction =
          event.key !== "Enter"
            ? null
            : current.current.onSend &&
                preferences().enter_behavior === "newline"
              ? event.metaKey || event.ctrlKey
                ? "send"
                : "newline"
              : event.shiftKey
                ? "newline"
                : "send";
        if (
          enterAction === "newline" &&
          view.state.selection.$from.depth > 1 &&
          view.state.selection.$from.node(-1).type.name === "listItem"
        ) {
          // Slack: Shift+Enter adds a list item; on an empty item it leaves the list.
          event.preventDefault();
          const { $from } = view.state.selection;
          const chain = editorHandle.current?.chain();
          if (!chain) return false;
          if ($from.parent.content.size === 0)
            chain.liftListItem("listItem").run();
          else chain.splitListItem("listItem").run();
          return true;
        }
        if (enterAction === "send") {
          event.preventDefault();
          if (current.current.onSend) {
            if (!slashRun.current()) current.current.onSend();
          } else if (!splitBlock(view.state, view.dispatch))
            view.dispatch(
              view.state.tr
                .replaceSelectionWith(
                  view.state.schema.nodes.hardBreak.create(),
                )
                .scrollIntoView(),
            );
          return true;
        }
        if (enterAction === "newline") {
          event.preventDefault();
          const { state } = view;
          const { $from, empty } = state.selection;
          // Plain lines become separate paragraphs, so a later line can be
          // quoted/code-blocked on its own as in Slack.
          if (
            $from.parent.type.name === "paragraph" &&
            splitBlock(state, view.dispatch)
          )
            return true;
          // Shift+Enter on an empty last line of a quote/code block leaves it.
          if (
            empty &&
            $from.parentOffset === $from.parent.content.size &&
            $from.nodeBefore?.type.name === "hardBreak"
          ) {
            const after = $from.after();
            const tr = state.tr
              .delete($from.pos - 1, $from.pos)
              .insert(after - 1, state.schema.nodes.paragraph.create());
            view.dispatch(
              tr
                .setSelection(TextSelection.near(tr.doc.resolve(after)))
                .scrollIntoView(),
            );
            return true;
          }
          const node = view.state.schema.nodes.hardBreak.create();
          view.dispatch(
            view.state.tr.replaceSelectionWith(node).scrollIntoView(),
          );
          return true;
        }
        return false;
      },
    },
    onTransaction: ({ editor }) => {
      const { selection } = editor.state;
      const { $from } = selection;
      const found =
        selection.empty && $from.parent.type.name !== "codeBlock"
          ? /(?:^|[\s(])([@#:])([\p{L}\p{N}_.+\-]*)$/u.exec(
              $from.parent.textBetween(
                Math.max(0, $from.parentOffset - 40),
                $from.parentOffset,
                undefined,
                "\ufffc",
              ),
            )
          : null;
      const slash =
        current.current.conversation && selection.empty
          ? /^\/([a-z0-9_-]*)$/i.exec(
              editor.state.doc.textBetween(0, $from.pos, "\n", "\ufffc"),
            )
          : null;
      const next = slash
        ? {
            trigger: "/",
            query: slash[1],
            from: $from.pos - slash[0].length,
            to: $from.pos,
          }
        : found && (found[1] !== ":" || found[2].length >= 2)
          ? {
              trigger: found[1],
              query: found[2],
              from: $from.pos - found[2].length - 1,
              to: $from.pos,
            }
          : null;
      setTypeahead((old) =>
        old?.trigger === next?.trigger &&
        old?.query === next?.query &&
        old?.from === next?.from
          ? old
          : next,
      );
      saved.current = {
        from: editor.state.selection.from,
        to: editor.state.selection.to,
      };
      setParagraph(
        editor.isActive("heading", { level: 1 })
          ? "h1"
          : editor.isActive("heading", { level: 2 })
            ? "h2"
            : editor.isActive("heading", { level: 3 })
              ? "h3"
              : "p",
      );
      setActive({
        bold: editor.isActive("bold"),
        italic: editor.isActive("italic"),
        underline: editor.isActive("underline"),
        strikeThrough: editor.isActive("strike"),
        code: editor.isActive("code"),
        insertOrderedList: editor.isActive("orderedList"),
        insertUnorderedList: editor.isActive("bulletList"),
        blockquote: editor.isActive("blockquote"),
        pre: editor.isActive("codeBlock"),
      });
    },
    onUpdate: ({ editor }) => {
      const root = document.createElement("div");
      root.innerHTML = editor.getHTML();
      const result = trimTrailingEmpty(fromDom(root));
      const visibleInline = (items: RichInline[]): RichInline[] =>
        items.map((i) =>
          i.type === "user"
            ? {
                type: "text",
                text: itemLabel(current.current.users, i.user_id, "@"),
              }
            : i.type === "channel"
              ? {
                  type: "text",
                  text: itemLabel(current.current.channels, i.channel_id, "#"),
                }
              : i,
        );
      const visible = result.map((b) =>
        b.type !== "rich_text"
          ? b
          : {
              ...b,
              elements: b.elements.map((e) =>
                e.type === "rich_text_list"
                  ? {
                      ...e,
                      elements: e.elements.map((section) => ({
                        ...section,
                        elements: visibleInline(section.elements),
                      })),
                    }
                  : { ...e, elements: visibleInline(e.elements) },
              ),
            },
      );
      const authorText = plainText(visible);
      const next = hasRichContent(authorText, result) ? result : null;
      const normalizedText = next ? authorText : "";
      editor.view.dom.dataset.empty = String(
        !hasRichContent(authorText, result),
      );
      last.current = { text: normalizedText, blocks: next };
      current.current.onChange(normalizedText, next);
    },
  });
  editorHandle.current = editor;
  useLayoutEffect(() => {
    if (!editor) return;
    const node = editor.view.dom as HTMLDivElement;
    local.current = node;
    if (editorRef) editorRef.current = node;
    node.dataset.empty = String(!hasRichContent(text, blocks));
    return () => {
      local.current = null;
      if (editorRef && editorRef.current === node) editorRef.current = null;
    };
  }, [editor, editorRef]);
  useLayoutEffect(() => {
    if (
      !editor ||
      (text === last.current.text && sameBlocks(blocks, last.current.blocks))
    )
      return;
    editor.commands.setContent(
      blocks?.length
        ? blockHtml(blocks, users, channels, messageLink)
        : `<p>${esc(text).replace(/\n/g, "<br>")}</p>`,
      { emitUpdate: false },
    );
    editor.view.updateState(
      EditorState.create({
        doc: editor.state.doc,
        schema: editor.schema,
        plugins: editor.state.plugins,
      }),
    );
    editor.view.dom.dataset.empty = String(!hasRichContent(text, blocks));
    saved.current = {
      from: editor.state.selection.from,
      to: editor.state.selection.to,
    };
    last.current = { text, blocks: blocks ?? null };
  }, [editor, text, blocks, users, channels]);
  useLayoutEffect(() => {
    if (!editor) return;
    const tokens: {
      pos: number;
      size: number;
      attrs: Record<string, unknown>;
    }[] = [];
    editor.state.doc.descendants((node, pos) => {
      if (node.type.name === "richToken" && node.attrs.kind === "message")
        tokens.push({ pos, size: node.nodeSize, attrs: node.attrs });
    });
    const transaction = editor.state.tr;
    for (const token of tokens.reverse()) {
      if (!messageLink || token.attrs.id !== messageLink.permalink) {
        transaction.replaceWith(
          token.pos,
          token.pos + token.size,
          editor.schema.text(String(token.attrs.id), [
            editor.schema.marks.link.create({ href: token.attrs.id }),
          ]),
        );
      } else if (token.attrs.label !== messageLink.label)
        transaction.setNodeMarkup(token.pos, undefined, {
          ...token.attrs,
          label: messageLink.label,
        });
    }
    if (transaction.docChanged)
      editor.view.dispatch(
        transaction
          .setMeta("addToHistory", false)
          .setMeta("preventUpdate", true),
      );
  }, [editor, messageLink?.permalink, messageLink?.label]);
  useEffect(() => {
    editor?.setEditable(!disabled, false);
    if (disabled) {
      setMenu(null);
      dialog.current?.close();
    }
  }, [editor, disabled]);
  useEffect(() => {
    if (editor && autoFocus && !disabled && !didAutoFocus.current) {
      // Inline edits and reopened drafts get the caret after the existing
      // text, as in Slack.
      editor.commands.focus("end");
      didAutoFocus.current = true;
    }
  }, [editor, autoFocus, disabled]);
  useEffect(() => {
    if (!editor) return;
    editor.setOptions({
      editorProps: {
        ...editor.options.editorProps,
        attributes: editorAttributes,
      },
    });
  }, [editor, label, describedBy, disabled, placeholder]);
  useLayoutEffect(() => {
    if (menu !== "paragraph") return;
    const position = () => {
      const trigger = paragraphTrigger.current?.getBoundingClientRect();
      const popup = paragraphMenu.current;
      if (!trigger || !popup) return;
      const height = popup.scrollHeight,
        below = window.innerHeight - trigger.bottom - 8,
        above = trigger.top - 8;
      const flip = height > below && above > below,
        maxHeight = Math.max(0, flip ? above : below);
      setMenuPosition({
        left: Math.max(
          8,
          Math.min(trigger.left, window.innerWidth - popup.offsetWidth - 8),
        ),
        top: flip
          ? Math.max(8, trigger.top - Math.min(height, maxHeight))
          : trigger.bottom,
        maxHeight,
      });
    };
    position();
    window.addEventListener("resize", position);
    window.addEventListener("scroll", position, true);
    return () => {
      window.removeEventListener("resize", position);
      window.removeEventListener("scroll", position, true);
    };
  }, [menu]);
  const remember = () => {
    if (editor)
      saved.current = {
        from: editor.state.selection.from,
        to: editor.state.selection.to,
      };
  };
  const restore = () => {
    if (!editor) return;
    const max = editor.state.doc.content.size;
    editor
      .chain()
      .focus()
      .setTextSelection({
        from: Math.min(saved.current.from, max),
        to: Math.min(saved.current.to, max),
      })
      .run();
  };
  useEffect(() => {
    if (!menu) return;
    const dismiss = (event: PointerEvent) => {
      if (!editorContainer.current?.contains(event.target as Node)) {
        setMenu(null);
        restore();
      }
    };
    document.addEventListener("pointerdown", dismiss);
    return () => document.removeEventListener("pointerdown", dismiss);
  }, [menu, editor]);
  const discreteEdit = (edit: () => void) => {
    if (!editor) return;
    editor.view.dispatch(closeHistory(editor.state.tr));
    try {
      edit();
    } finally {
      editor.view.dispatch(closeHistory(editor.state.tr));
    }
  };
  const command = (cmd: string, value?: string) => {
    if (!editor || disabled) return;
    restore();
    discreteEdit(() => {
      const chain = editor.chain().focus();
      if (cmd === "bold") chain.toggleBold().run();
      else if (cmd === "italic") chain.toggleItalic().run();
      else if (cmd === "underline") chain.toggleUnderline().run();
      else if (cmd === "strikeThrough") chain.toggleStrike().run();
      else if (cmd === "fontName") chain.toggleMark("code").run();
      else if (cmd === "insertHorizontalRule") {
        const { state, view } = editor;
        const { $from } = state.selection;
        let depth = $from.depth;
        while (depth > 1 && $from.node(depth - 1).type.name !== "richRoot")
          depth--;
        const pos = depth ? $from.after(depth) : state.selection.to;
        const tr = state.tr.insert(pos, [
          state.schema.nodes.horizontalRule.create(),
          state.schema.nodes.paragraph.create(),
        ]);
        view.dispatch(
          tr
            .setSelection(TextSelection.near(tr.doc.resolve(pos + 2)))
            .scrollIntoView(),
        );
      } else {
        const list =
          cmd === "insertOrderedList"
            ? "orderedList"
            : cmd === "insertUnorderedList"
              ? "bulletList"
              : null;
        const sameList = list && editor.isActive(list);
        if (editor.isActive("listItem")) chain.liftListItem("listItem");
        if (sameList) {
          chain.run();
          return;
        }
        chain.setNode("paragraph");
        if (list === "orderedList") chain.toggleOrderedList();
        else if (list === "bulletList") chain.toggleBulletList();
        else if (value === "blockquote") chain.setNode("blockquote");
        else if (value === "pre") chain.setNode("codeBlock");
        else if (value && /^h[1-3]$/.test(value))
          chain.setNode("heading", {
            level: Number(value[1]),
            headerLevel: value[1],
          });
        chain.run();
      }
    });
  };
  // Slack keyboard formatting; Cmd/Ctrl+B/I/U and Undo/Redo come from StarterKit.
  shortcut.current = (event) => {
    if (!(event.metaKey || event.ctrlKey) || !event.shiftKey || disabled)
      return false;
    const key = event.code;
    const run = (fn: () => void) => {
      event.preventDefault();
      fn();
      return true;
    };
    if (event.altKey)
      return key === "KeyC"
        ? run(() => command("formatBlock", active.pre ? "p" : "pre"))
        : false;
    if (key === "KeyX") return run(() => command("strikeThrough"));
    if (key === "KeyC") return run(() => command("fontName"));
    if (key === "KeyU") return run(() => linkOpen.current());
    if (key === "Digit7") return run(() => command("insertOrderedList"));
    if (key === "Digit8") return run(() => command("insertUnorderedList"));
    if (key === "Digit9")
      return run(() =>
        command("formatBlock", active.blockquote ? "p" : "blockquote"),
      );
    return false;
  };
  const typeaheadItems: {
    key: string;
    label: string;
    html: string;
    note?: string;
    description?: string;
    run?(): void;
  }[] = [];
  if (typeahead) {
    const q = typeahead.query.toLowerCase();
    if (typeahead.trigger === "/")
      for (const c of SLASH_COMMANDS) {
        if (!c.name.startsWith(q)) continue;
        typeaheadItems.push({
          key: c.name,
          label: `/${c.name}${c.usage ? ` ${c.usage}` : ""}`,
          html: `/${c.name}&nbsp;`,
          description: c.description,
          note: c.unavailable ? "Not available" : undefined,
        });
      }
    if (typeahead.trigger === "/" && conversation)
      for (const shortcut of slashShortcuts(q, conversation))
        typeaheadItems.push({
          key: `shortcut:${shortcut.id}`,
          label: shortcut.label,
          html: "",
          description: "Shortcut",
          run: () => {
            const root = editorContainer.current;
            void runShortcut(shortcut.id, conversation, root).then((outcome) =>
              setSlashNotice(
                outcome.notice
                  ? { text: outcome.notice, error: outcome.kind === "error" }
                  : null,
              ),
            );
          },
        });
    else if (typeahead.trigger === ":")
      for (const e of searchEmoji(q, 8))
        typeaheadItems.push({
          key: e.id,
          label: `${emojiSkin(e, preferredSkinTone()).native} :${e.id}:`,
          html: emojiToken(e),
        });
    else {
      const kind = typeahead.trigger === "@" ? "user" : "channel";
      const all = ((kind === "user" ? users : channels) ?? []) as unknown as {
        id: string;
        deleted?: boolean;
        name?: string;
        real_name?: string;
      }[];
      // Slack lists conversation members first and marks everyone else.
      const items =
        kind === "user" && memberIds
          ? [
              ...all.filter((u) => memberIds.has(u.id)),
              ...all.filter((u) => !memberIds.has(u.id)),
            ]
          : all;
      for (const item of items) {
        if (typeaheadItems.length >= 8) break;
        if (item.deleted) continue;
        const name = itemLabel([item], item.id, typeahead.trigger);
        const display =
          (
            item as {
              display_name?: string;
              profile?: { display_name?: string };
            }
          ).display_name ||
          (item as { profile?: { display_name?: string } }).profile
            ?.display_name;
        const hay =
          `${name} ${item.name ?? ""} ${item.real_name ?? ""} ${display ?? ""}`.toLowerCase();
        if (hay.includes(q))
          typeaheadItems.push({
            key: item.id,
            // Slack: full name (or display name, per preference) with the handle muted.
            label:
              kind === "user"
                ? name.slice(1) + (item.id === currentUserId ? " (you)" : "")
                : name,
            description:
              kind === "user" && (display || item.name) !== name.slice(1)
                ? display || item.name
                : undefined,
            html: `<span contenteditable="false" data-${kind}="${esc(item.id)}">${esc(name)}</span>&nbsp;`,
            note:
              kind === "user" && memberIds && !memberIds.has(item.id)
                ? "Not in channel"
                : undefined,
          });
      }
      if (kind === "user" && !conversation?.is_im)
        for (const b of BROADCASTS)
          if (b.range.startsWith(q))
            typeaheadItems.push({
              key: `!${b.range}`,
              label: `@${b.range}`,
              html: `<span contenteditable="false" data-broadcast="${b.range}">@${b.range}</span>&nbsp;`,
              description: b.description,
            });
    }
  }
  const pickTypeahead = (index: number) => {
    const item = typeaheadItems[index];
    if (!editor || !typeahead || !item) return;
    const { from, to } = typeahead;
    if (typeahead.trigger === ":") recordRecentEmoji(item.key);
    if (item.run) {
      discreteEdit(() => {
        editor.chain().focus().deleteRange({ from, to }).run();
      });
      setTypeahead(null);
      item.run();
      return;
    }
    discreteEdit(() => {
      editor.chain().focus().insertContentAt({ from, to }, item.html).run();
    });
    setTypeahead(null);
  };
  const shownIndex = Math.min(
    typeaheadIndex,
    Math.max(0, typeaheadItems.length - 1),
  );
  // Runs a "/command" instead of sending it. Returns true when handled.
  slashRun.current = () => {
    if (!editor || !conversation || disabled) return false;
    const source = commandSource(last.current.text, last.current.blocks);
    if (!parseSlash(source)) return false;
    if (slashBusy.current) return true;
    slashBusy.current = true;
    setTypeahead(null);
    void runSlash(source, {
      channel: conversation,
      currentUserId,
      users: users ?? [],
      channels: channels ?? [],
    })
      .then((outcome) => {
        if (!outcome) return;
        if (outcome.kind === "send") {
          setSlashNotice(null);
          editor.commands.setContent(outcome.html, { emitUpdate: true });
          // Send once the parent has the rewritten draft.
          window.setTimeout(() => current.current.onSend?.(), 0);
          return;
        }
        setSlashNotice(
          outcome.notice
            ? { text: outcome.notice, error: outcome.kind === "error" }
            : null,
        );
        if (outcome.kind === "done") editor.commands.clearContent(true);
      })
      .finally(() => {
        slashBusy.current = false;
      });
    return true;
  };
  // The send button submits the surrounding form; intercept commands there too.
  useEffect(() => {
    const form = editorContainer.current?.closest("form");
    if (!form || !conversation) return;
    const submit = (event: Event) => {
      if (slashRun.current()) {
        event.preventDefault();
        event.stopPropagation();
      }
    };
    form.addEventListener("submit", submit);
    return () => form.removeEventListener("submit", submit);
  }, [!!conversation]);
  typeaheadKey.current = (event) => {
    if (!typeahead || !typeaheadItems.length) return false;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const n = typeaheadItems.length;
      setTypeaheadIndex(
        (shownIndex + (event.key === "ArrowDown" ? 1 : n - 1)) % n,
      );
      return true;
    }
    // A fully typed command runs on Enter instead of being re-picked.
    if (
      event.key === "Enter" &&
      typeahead.trigger === "/" &&
      typeaheadItems[shownIndex]?.key === typeahead.query.toLowerCase()
    ) {
      // In "Enter adds a new line" mode, plain Enter still runs the open command.
      if (
        !event.shiftKey &&
        !(event.metaKey || event.ctrlKey) &&
        current.current.onSend &&
        preferences().enter_behavior === "newline" &&
        slashRun.current()
      ) {
        event.preventDefault();
        return true;
      }
      return false;
    }
    if ((event.key === "Enter" && !event.shiftKey) || event.key === "Tab") {
      event.preventDefault();
      pickTypeahead(shownIndex);
      return true;
    }
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      setTypeahead(null);
      return true;
    }
    return false;
  };
  // "@" (and "/") insert the trigger and open the inline listbox, as in Slack.
  const startTrigger = (trigger: "@" | "/") => {
    if (!editor || disabled) return;
    restore();
    setMenu(null);
    discreteEdit(() => {
      if (trigger === "/") {
        const start = TextSelection.atStart(editor.state.doc).from;
        editor
          .chain()
          .focus()
          .insertContentAt(start, { type: "text", text: "/" })
          .setTextSelection(start + 1)
          .run();
        return;
      }
      const { $from } = editor.state.selection;
      const before = $from.parent.textBetween(
        Math.max(0, $from.parentOffset - 1),
        $from.parentOffset,
        undefined,
        "\ufffc",
      );
      editor
        .chain()
        .focus()
        .insertContent({
          type: "text",
          text: before && !/\s/.test(before) ? " @" : "@",
        })
        .run();
    });
  };
  const insert = (html: string) => {
    if (!editor || disabled) return;
    restore();
    discreteEdit(() => {
      editor.chain().focus().insertContent(html).run();
    });
    remember();
    setMenu(null);
  };
  const openLink = () => {
    if (!editor || disabled) return;
    remember();
    const { selection, schema } = editor.state;
    const range = getMarkRange(selection.$from, schema.marks.link);
    const selected =
      range &&
      (selection.empty ||
        (selection.from >= range.from && selection.to <= range.to))
        ? range
        : { from: selection.from, to: selection.to };
    linkRange.current = selected;
    setLinkText(editor.state.doc.textBetween(selected.from, selected.to, "\n"));
    setLinkUrl(
      range && selected === range
        ? (editor.getAttributes("link").href ?? "")
        : "",
    );
    setLinkError("");
    dialog.current?.showModal();
    linkInput.current?.focus();
  };
  linkOpen.current = openLink;
  const closeLink = () => {
    dialog.current?.close();
    restore();
  };
  const saveLink = () => {
    if (!editor || disabled) return;
    const url = urlInput.current?.value ?? "";
    const text = linkInput.current?.value || url;
    if (!safeHref(url)) {
      setLinkError("Enter a valid http, https, or mailto link.");
      return;
    }
    dialog.current?.close();
    discreteEdit(() => {
      const { from, to } = linkRange.current;
      const { state, view } = editor;
      const link = state.schema.marks.link;
      if (from < to && state.doc.textBetween(from, to, "\n") === text) {
        const tr = state.tr
          .removeMark(from, to, link)
          .addMark(from, to, link.create({ href: url }));
        view.dispatch(
          tr
            .setSelection(TextSelection.near(tr.doc.resolve(to)))
            .scrollIntoView(),
        );
        editor.commands.focus();
      } else {
        const marks = state.doc
          .resolve(from)
          .marks()
          .filter((mark) => mark.type !== link);
        const node = state.schema.text(text, [
          ...marks,
          link.create({ href: url }),
        ]);
        const tr = state.tr.replaceWith(from, to, node);
        view.dispatch(
          tr
            .setSelection(
              TextSelection.near(tr.doc.resolve(from + node.nodeSize)),
            )
            .scrollIntoView(),
        );
        editor.commands.focus();
      }
    });
    remember();
  };
  const tool = (
    name: string,
    symbol: ReactNode,
    cmd: string,
    value?: string,
  ) => (
    <button
      type="button"
      disabled={disabled}
      aria-label={name}
      title={name}
      aria-pressed={
        cmd === "formatBlock"
          ? !!active[value ?? ""]
          : [
                "bold",
                "italic",
                "underline",
                "strikeThrough",
                "insertOrderedList",
                "insertUnorderedList",
              ].includes(cmd)
            ? !!active[cmd]
            : undefined
      }
      onMouseDown={(e) => e.preventDefault()}
      onClick={() =>
        command(
          cmd,
          cmd === "formatBlock" && value && active[value] ? "p" : value,
        )
      }
    >
      {symbol}
    </button>
  );
  const picker = (
    name: string,
    which: "paragraph" | "emoji",
    symbol: ReactNode,
  ) => (
    <button
      type="button"
      ref={which === "paragraph" ? paragraphTrigger : undefined}
      disabled={disabled}
      aria-label={name}
      title={name}
      aria-expanded={menu === which}
      aria-haspopup={which === "paragraph" ? "menu" : "dialog"}
      onMouseDown={(e) => e.preventDefault()}
      onClick={() => {
        remember();
        setMenu(menu === which ? null : which);
      }}
    >
      {symbol}
      {which === "paragraph" && <span aria-hidden="true">⌄</span>}
    </button>
  );
  return (
    <div
      ref={editorContainer}
      className={`rich-editor rich-editor--${variant}`}
      onKeyDown={(e) => {
        if (e.key === "Escape" && (menu || dialog.current?.open)) {
          e.preventDefault();
          e.stopPropagation();
          if (dialog.current?.open) closeLink();
          else {
            setMenu(null);
            restore();
          }
        }
      }}
    >
      {toolbar && (
        <div className="rich-toolbar" role="toolbar" aria-label="Formatting">
          {tool("Bold", <strong>B</strong>, "bold")}
          {tool("Italic", <em>I</em>, "italic")}
          {tool("Underline", <u>U</u>, "underline")}
          {tool("Strikethrough", <s>S</s>, "strikeThrough")}
          {picker(
            (
              {
                p: "Paragraph",
                h1: "Big heading",
                h2: "Medium heading",
                h3: "Small heading",
              } as Record<string, string>
            )[paragraph] ?? "Paragraph",
            "paragraph",
            (
              {
                p: "¶",
                h1: "H1",
                h2: "H2",
                h3: "H3",
              } as Record<string, string>
            )[paragraph] ?? "¶",
          )}
          <button
            type="button"
            disabled={disabled}
            aria-label="Link"
            title="Link"
            onMouseDown={(e) => e.preventDefault()}
            onClick={openLink}
          >
            ↗
          </button>
          {tool("Ordered list", "1.", "insertOrderedList")}
          {tool("Bulleted list", "•", "insertUnorderedList")}
          {tool("Blockquote", "❝", "formatBlock", "blockquote")}
          <button
            type="button"
            disabled={disabled}
            aria-label="Code"
            title="Code"
            aria-pressed={!!active.code}
            onMouseDown={(e) => e.preventDefault()}
            onClick={() =>
              command(
                "fontName",
                active.code && local.current
                  ? getComputedStyle(local.current).fontFamily
                  : "monospace",
              )
            }
          >
            {"</>"}
          </button>
          {tool("Code block", "{ }", "formatBlock", "pre")}
          {tool("Divider", "―", "insertHorizontalRule")}
        </div>
      )}
      {menu === "paragraph" && (
        <div
          ref={paragraphMenu}
          className="rich-menu"
          style={{
            left: menuPosition.left,
            top: menuPosition.top,
            maxHeight: menuPosition.maxHeight,
          }}
          role="menu"
          aria-label="Paragraph style"
          onKeyDown={(e) => {
            if (["ArrowDown", "ArrowUp", "Home", "End"].includes(e.key)) {
              e.preventDefault();
              const items = Array.from(
                e.currentTarget.querySelectorAll<HTMLButtonElement>(
                  '[role="menuitemradio"]',
                ),
              );
              const index = items.indexOf(
                document.activeElement as HTMLButtonElement,
              );
              items[
                e.key === "Home"
                  ? 0
                  : e.key === "End"
                    ? items.length - 1
                    : (index +
                        (e.key === "ArrowDown" ? 1 : -1) +
                        items.length) %
                      items.length
              ]?.focus();
            }
          }}
        >
          {[
            ["Paragraph", "p"],
            ["Big heading", "h1"],
            ["Medium heading", "h2"],
            ["Small heading", "h3"],
          ].map(([name, tag]) => (
            <button
              type="button"
              role="menuitemradio"
              aria-checked={paragraph === tag}
              autoFocus={paragraph === tag}
              key={tag}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => {
                command("formatBlock", tag);
                setMenu(null);
              }}
            >
              {name}
            </button>
          ))}
        </div>
      )}
      {slashNotice ? (
        <div
          className={`slash-notice${slashNotice.error ? " is-error" : ""}`}
          role={slashNotice.error ? "alert" : "status"}
        >
          <span className="slash-notice-label">Only visible to you</span>
          <span className="slash-notice-text">{slashNotice.text}</span>
          <button
            type="button"
            aria-label="Dismiss"
            onClick={() => setSlashNotice(null)}
          >
            ×
          </button>
        </div>
      ) : null}
      <EditorContent editor={editor} />
      {typeahead && typeaheadItems.length > 0 && !disabled && (
        <div
          className="rich-picker rich-typeahead"
          role="listbox"
          aria-label={
            typeahead.trigger === ":"
              ? "Emoji suggestions"
              : typeahead.trigger === "@"
                ? "Member suggestions"
                : typeahead.trigger === "/"
                  ? "Slash commands"
                  : "Channel suggestions"
          }
        >
          {typeaheadItems.map((item, index) => (
            <button
              type="button"
              role="option"
              key={item.key}
              aria-selected={index === shownIndex}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => pickTypeahead(index)}
            >
              {item.label}
              {item.description ? (
                <span className="rich-typeahead-description">
                  {item.description}
                </span>
              ) : null}
              {item.note ? (
                <span className="rich-typeahead-note"> {item.note}</span>
              ) : null}
            </button>
          ))}
        </div>
      )}
      {messageLink?.preview_enabled &&
      messageLink.preview &&
      onRemoveLinkPreview ? (
        <div className="message-link-preview">
          <button
            type="button"
            className="message-link-preview-remove"
            aria-label="Remove link preview"
            disabled={disabled}
            onClick={() => {
              onRemoveLinkPreview();
              editor?.commands.focus(undefined, { scrollIntoView: false });
            }}
          >
            ×
          </button>
          <strong>{messageLink.preview.author_name}</strong>
          <RichMessage
            text={messageLink.preview.text}
            blocks={messageLink.preview.blocks}
            users={users}
            channels={channels}
            currentUserId={currentUserId}
          />
          <span>
            {messageLink.preview.kind === "im"
              ? "Direct Message"
              : `${messageLink.preview.thread_ts && messageLink.preview.thread_ts !== messageLink.preview.ts ? "From a thread in " : messageLink.preview.thread_ts ? "Thread in " : "Posted in "}${messageLink.preview.is_private ? "🔒 " : "#"}${messageLink.preview.label}`}
          </span>
        </div>
      ) : null}
      {children}
      <div className="rich-actions composer-actions">
        {variant === "compose" && attach}
        {variant === "compose" && !attach && (
          <Unavailable name="Attach">
            <Icon name="plus" />
          </Unavailable>
        )}
        <button
          type="button"
          disabled={disabled}
          aria-label="Show formatting"
          title={toolbar ? "Hide formatting" : "Show formatting"}
          aria-pressed={toolbar}
          onClick={() => setToolbar(!toolbar)}
        >
          Aa
        </button>
        {picker("Emoji", "emoji", <Icon name="emoji" />)}
        <button
          type="button"
          disabled={disabled}
          aria-label="Mention someone"
          title="Mention someone"
          onMouseDown={(e) => e.preventDefault()}
          onClick={() => startTrigger("@")}
        >
          @
        </button>
        {conversation && variant === "compose" ? (
          <button
            type="button"
            disabled={disabled}
            aria-label="Run shortcut"
            title="Run shortcut"
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => startTrigger("/")}
          >
            /
          </button>
        ) : null}
        {manageDrafts &&
        variant === "compose" &&
        conversation &&
        hasRichContent(text, blocks) ? (
          <span className="manage-drafts">
            <button
              type="button"
              disabled={disabled}
              aria-label="Manage drafts"
              title="Manage drafts"
              aria-haspopup="menu"
              aria-expanded={menu === "drafts"}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => {
                remember();
                setMenu(menu === "drafts" ? null : "drafts");
              }}
            >
              <Icon name="compose" />
            </button>
            {menu === "drafts" ? (
              <div
                className="rich-menu manage-drafts-menu"
                role="menu"
                aria-label="Manage drafts"
                onKeyDown={(e) => {
                  if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
                  e.preventDefault();
                  const items = Array.from(
                    e.currentTarget.querySelectorAll<HTMLButtonElement>(
                      "button",
                    ),
                  );
                  const index = items.indexOf(
                    document.activeElement as HTMLButtonElement,
                  );
                  items[
                    (index + (e.key === "ArrowDown" ? 1 : items.length - 1)) %
                      items.length
                  ]?.focus();
                }}
              >
                <button
                  type="button"
                  role="menuitemradio"
                  aria-checked="true"
                  autoFocus
                  onClick={() => {
                    setMenu(null);
                    restore();
                  }}
                >
                  {text.length > 60 ? `${text.slice(0, 60)}…` : text}
                </button>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setMenu(null);
                    const draft = { text, blocks: blocks ?? null };
                    void saveComposeDraft({
                      id: crypto.randomUUID(),
                      users: [],
                      channel: conversation.id,
                      name: "",
                      expected_name: "",
                      text: draft.text,
                      blocks: draft.blocks,
                      revision: 0,
                      deleted: false,
                    })
                      .then(() => {
                        editor?.commands.clearContent(true);
                        editor?.commands.focus();
                      })
                      .catch((reason: unknown) =>
                        setSlashNotice({
                          text: `Couldn't save the draft: ${reason instanceof Error ? reason.message : "try again"}`,
                          error: true,
                        }),
                      );
                  }}
                >
                  Save as draft
                </button>
              </div>
            ) : null}
          </span>
        ) : null}
        <span className="rich-actions-end">{actions}</span>
      </div>
      {menu === "emoji" && (
        <div className="rich-picker" role="dialog" aria-label="Emoji">
          <EmojiPicker
            label="Emoji name"
            onPick={({ entry, native, unified }) =>
              entry &&
              insert(
                `<span contenteditable="false" data-emoji="${esc(entry.id)}" data-unicode="${esc(unified ?? "")}">${esc(native)}</span>&nbsp;`,
              )
            }
          />
        </div>
      )}
      <dialog
        ref={dialog}
        className="rich-link-dialog"
        aria-labelledby={dialogTitle}
        onKeyDown={(e) => {
          if (
            e.key === "Enter" &&
            !e.nativeEvent.isComposing &&
            e.target instanceof HTMLInputElement
          ) {
            e.preventDefault();
            e.stopPropagation();
            saveLink();
          }
        }}
        onCancel={(e) => {
          e.preventDefault();
          e.stopPropagation();
          closeLink();
        }}
      >
        <div className="rich-dialog-head">
          <h2 id={dialogTitle}>Add link</h2>
          <button type="button" aria-label="Close" onClick={closeLink}>
            ×
          </button>
        </div>
        <label>
          Text
          <input
            ref={linkInput}
            value={linkText}
            onInput={(e) => setLinkText(e.currentTarget.value)}
            onChange={(e) => setLinkText(e.target.value)}
          />
        </label>
        <label>
          Link
          <input
            ref={urlInput}
            value={linkUrl}
            onInput={(e) => setLinkUrl(e.currentTarget.value)}
            onChange={(e) => setLinkUrl(e.target.value)}
          />
        </label>
        {linkError && <p role="alert">{linkError}</p>}
        <div>
          <button type="button" onClick={closeLink}>
            Cancel
          </button>
          <button
            type="button"
            disabled={!safeHref(linkUrl)}
            onClick={saveLink}
          >
            Save
          </button>
        </div>
      </dialog>
    </div>
  );
}

import {
  useEffect,
  useLayoutEffect,
  useId,
  useRef,
  useState,
  type ReactNode,
  type RefObject,
} from "react";
import {
  Node as TiptapNode,
  Mark,
  Extension,
  getMarkRange,
} from "@tiptap/core";
import { EditorContent, useEditor } from "@tiptap/react";
import StarterKit from "@tiptap/starter-kit";
import { EditorState, TextSelection } from "@tiptap/pm/state";
import { splitBlock } from "@tiptap/pm/commands";
import { closeHistory } from "@tiptap/pm/history";
import emojiData from "@emoji-mart/data/sets/15/native.json";
import type { User, Channel } from "./api";
import { Icon, Unavailable } from "./icons";
import {
  namedEmoji,
  hasRichContent,
  plainText,
  safeHref,
  sameBlocks,
  type RichBlocks,
  type RichElement,
  type RichInline,
  type RichStyle,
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
  children?: ReactNode;
  variant?: "compose" | "edit";
  describedBy?: string;
};
const esc = (s: string) =>
  s
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
const attrs = (b: { block_id?: string }) =>
  b.block_id ? ` data-block-id="${esc(b.block_id)}"` : "";
function itemLabel(items: unknown[] | undefined, id: string, prefix: string) {
  const item = items?.find((x) => (x as { id?: string }).id === id) as
    | { name?: string; display_name?: string; real_name?: string }
    | undefined;
  return prefix + (item?.display_name || item?.real_name || item?.name || id);
}
function inlineHtml(
  items: RichInline[],
  users?: User[],
  channels?: Channel[],
): string {
  return items
    .map((i) => {
      let s =
        i.type === "text"
          ? esc(i.text).replace(/\n/g, "<br>")
          : i.type === "link"
            ? safeHref(i.url)
              ? `<a href="${esc(i.url)}">${esc(i.text ?? i.url)}</a>`
              : esc(i.text ?? i.url)
            : i.type === "user"
              ? `<span contenteditable="false" data-user="${esc(i.user_id)}">${esc(itemLabel(users, i.user_id, "@"))}</span>`
              : i.type === "channel"
                ? `<span contenteditable="false" data-channel="${esc(i.channel_id)}">${esc(itemLabel(channels, i.channel_id, "#"))}</span>`
                : `<span contenteditable="false" data-emoji="${esc(i.name)}" data-unicode="${esc(i.unicode ?? "")}">${esc(namedEmoji(i.name, i.unicode))}</span>`;
      for (const [key, tag] of [
        ["code", 'font face="monospace"'],
        ["strike", "s"],
        ["underline", "u"],
        ["italic", "em"],
        ["bold", "strong"],
      ] as const)
        if (i.style?.[key])
          s =
            key === "code"
              ? `<font face="monospace">${s}</font>`
              : `<${tag}>${s}</${tag}>`;
      return s;
    })
    .join("");
}
function blockHtml(blocks: RichBlocks, users?: User[], channels?: Channel[]) {
  return blocks
    .map((b) =>
      b.type === "divider"
        ? `<hr${attrs(b)}>`
        : b.type === "header"
          ? `<h${b.level ?? 1}${attrs(b)} data-header-level="${b.level ?? ""}" data-header-emoji="${b.text.emoji === undefined ? "" : String(b.text.emoji)}">${esc(b.text.text)}</h${b.level ?? 1}>`
          : `<div data-rich-root${attrs(b)}>${b.elements.map((e) => (e.type === "rich_text_list" ? `<${e.style === "ordered" ? "ol" : "ul"}${e.indent === undefined ? "" : ` data-indent="${e.indent}"`}${e.border === undefined ? "" : ` data-border="${e.border}"`}>${e.elements.map((s) => `<li>${inlineHtml(s.elements, users, channels)}</li>`).join("")}</${e.style === "ordered" ? "ol" : "ul"}>` : e.type === "rich_text_section" ? `<p>${inlineHtml(e.elements, users, channels)}</p>` : e.type === "rich_text_quote" ? `<blockquote${e.border === undefined ? "" : ` data-border="${e.border}"`}>${inlineHtml(e.elements, users, channels)}</blockquote>` : `<pre${e.border === undefined ? "" : ` data-border="${e.border}"`}>${inlineHtml(e.elements, users, channels)}</pre>`)).join("")}</div>`,
    )
    .join("");
}
function inlineNodes(
  nodes: NodeListOf<ChildNode> | ChildNode[],
  style: RichStyle = {},
): RichInline[] {
  const out: RichInline[] = [];
  const push = (item: RichInline) => {
    if (Object.keys(style).length) item.style = { ...style };
    out.push(item);
  };
  for (const n of Array.from(nodes)) {
    if (n.nodeType === Node.TEXT_NODE) {
      if (n.textContent) push({ type: "text", text: n.textContent });
      continue;
    }
    if (!(n instanceof HTMLElement)) continue;
    const tag = n.tagName;
    if (tag === "BR") {
      push({ type: "text", text: "\n" });
      continue;
    }
    if (n.dataset.user) {
      push({ type: "user", user_id: n.dataset.user });
      continue;
    }
    if (n.dataset.channel) {
      push({ type: "channel", channel_id: n.dataset.channel });
      continue;
    }
    if (n.dataset.emoji) {
      push({
        type: "emoji",
        name: n.dataset.emoji,
        ...(n.dataset.unicode ? { unicode: n.dataset.unicode } : {}),
      });
      continue;
    }
    if (tag === "A" && safeHref(n.getAttribute("href") ?? "")) {
      const parts = inlineNodes(n.childNodes, style);
      for (const part of parts) {
        if (part.type === "text")
          out.push({
            type: "link",
            url: n.getAttribute("href")!,
            text: part.text,
            ...(part.style ? { style: part.style } : {}),
          });
        else out.push(part);
      }
      if (!parts.length)
        push({ type: "link", url: n.getAttribute("href")!, text: "" });
      continue;
    }
    const next = { ...style };
    if (tag === "B" || tag === "STRONG") next.bold = true;
    if (tag === "I" || tag === "EM") next.italic = true;
    if (tag === "U") next.underline = true;
    if (tag === "S" || tag === "STRIKE" || tag === "DEL") next.strike = true;
    if (tag === "CODE") next.code = true;
    if (tag === "FONT" && n.hasAttribute("face")) {
      if (n.getAttribute("face")?.toLowerCase() === "monospace")
        next.code = true;
      else delete next.code;
    }
    if (tag === "DIV" || tag === "P") {
      if (out.length && !inlineTextEndsWithNewline(out))
        out.push({
          type: "text",
          text: "\n",
          ...(Object.keys(style).length ? { style: { ...style } } : {}),
        });
      out.push(...inlineNodes(n.childNodes, next));
      continue;
    }
    out.push(...inlineNodes(n.childNodes, next));
  }
  return out;
}
function inlineTextEndsWithNewline(items: RichInline[]) {
  const last = items[items.length - 1];
  return last?.type === "text" && last.text.endsWith("\n");
}
function fromDom(root: HTMLElement): RichBlocks {
  const blocks: RichBlocks = [];
  let pending: RichElement[] = [];
  let loose: RichInline[] = [];
  const flushLoose = () => {
    if (loose.length) {
      pending.push({ type: "rich_text_section", elements: loose });
      loose = [];
    }
  };
  const flush = () => {
    flushLoose();
    if (pending.length) {
      blocks.push({ type: "rich_text", elements: pending });
      pending = [];
    }
  };
  const visit = (n: Node) => {
    if (n instanceof HTMLHRElement) {
      flush();
      blocks.push({
        type: "divider",
        ...(n.dataset.blockId ? { block_id: n.dataset.blockId } : {}),
      });
      return;
    }
    if (n instanceof HTMLElement && /^H[1-3]$/.test(n.tagName)) {
      flush();
      blocks.push({
        type: "header",
        ...(n.dataset.headerLevel === ""
          ? {}
          : { level: Number(n.tagName[1]) as 1 | 2 | 3 }),
        text: {
          type: "plain_text",
          text: n.textContent ?? "",
          ...(n.dataset.headerEmoji === ""
            ? {}
            : { emoji: n.dataset.headerEmoji !== "false" }),
        },
        ...(n.dataset.blockId ? { block_id: n.dataset.blockId } : {}),
      });
      return;
    }
    if (n instanceof HTMLElement && n.hasAttribute("data-rich-root")) {
      flush();
      Array.from(n.childNodes).forEach(visit);
      flushLoose();
      if (pending.length) {
        blocks.push({
          type: "rich_text",
          elements: pending,
          ...(n.dataset.blockId ? { block_id: n.dataset.blockId } : {}),
        });
        pending = [];
      }
      return;
    }
    if (
      n instanceof HTMLElement &&
      ["OL", "UL", "BLOCKQUOTE", "PRE", "P", "DIV"].includes(n.tagName)
    )
      flushLoose();
    if (
      n instanceof HTMLElement &&
      (n.tagName === "OL" || n.tagName === "UL")
    ) {
      const baseIndent = Number(n.dataset.indent ?? 0);
      const lists = (list: HTMLElement, depth: number) => {
        let sections: { type: "rich_text_section"; elements: RichInline[] }[] =
          [];
        const emitList = () => {
          if (!sections.length) return;
          pending.push({
            type: "rich_text_list",
            style: list.tagName === "OL" ? "ordered" : "bullet",
            ...(list.dataset.indent === undefined && depth === 0
              ? {}
              : {
                  indent: Math.min(
                    20,
                    list.dataset.indent === undefined
                      ? baseIndent + depth
                      : Number(list.dataset.indent),
                  ),
                }),
            ...(list.dataset.border === undefined
              ? {}
              : { border: Number(list.dataset.border) }),
            elements: sections,
          });
          sections = [];
        };
        for (const li of Array.from(list.children)) {
          if (li.tagName !== "LI") continue;
          const content = Array.from(li.childNodes).filter(
            (child) =>
              !(
                child instanceof HTMLElement &&
                (child.tagName === "UL" || child.tagName === "OL")
              ),
          );
          sections.push({
            type: "rich_text_section",
            elements: inlineNodes(content),
          });
          for (const child of Array.from(li.children)) {
            if (
              child instanceof HTMLElement &&
              (child.tagName === "UL" || child.tagName === "OL")
            ) {
              emitList();
              lists(child, depth + 1);
            }
          }
        }
        emitList();
      };
      lists(n, 0);
      return;
    }
    if (
      n instanceof HTMLElement &&
      (n.tagName === "BLOCKQUOTE" || n.tagName === "PRE")
    ) {
      pending.push({
        type:
          n.tagName === "PRE" ? "rich_text_preformatted" : "rich_text_quote",
        elements: inlineNodes(n.childNodes),
        ...(n.dataset.border === undefined
          ? {}
          : { border: Number(n.dataset.border) }),
      });
      return;
    }
    if (
      n instanceof HTMLElement &&
      (n.tagName === "P" || n.tagName === "DIV")
    ) {
      pending.push({
        type: "rich_text_section",
        elements: inlineNodes(n.childNodes),
      });
      return;
    }
    loose.push(...inlineNodes([n as ChildNode]));
  };
  Array.from(root.childNodes).forEach(visit);
  flush();
  return blocks;
}
function sanitize(html: string, users?: User[], channels?: Channel[]): string {
  const template = document.createElement("template");
  template.innerHTML = html;
  const convert = (n: Node): string => {
    if (n.nodeType === Node.TEXT_NODE) return esc(n.textContent ?? "");
    if (!(n instanceof HTMLElement)) return "";
    const tag = n.tagName.toLowerCase();
    if (
      ["script", "style", "img", "iframe", "object", "svg", "math"].includes(
        tag,
      )
    )
      return "";
    const inner = Array.from(n.childNodes).map(convert).join("");
    if (tag === "code" && n.closest("pre")) return inner;
    if (tag === "blockquote") {
      const quote = document.createElement("template");
      quote.innerHTML = inner;
      return `<blockquote>${inlineHtml(inlineNodes(quote.content.childNodes), users, channels)}</blockquote>`;
    }
    if (tag === "span") {
      const user = n.dataset.user,
        channel = n.dataset.channel,
        emoji = n.dataset.emoji,
        unicode = n.dataset.unicode;
      const id = /^[A-Za-z0-9_+\-]+$/;
      if (user && id.test(user))
        return `<span contenteditable="false" data-user="${esc(user)}">${esc(n.textContent ?? "")}</span>`;
      if (channel && id.test(channel))
        return `<span contenteditable="false" data-channel="${esc(channel)}">${esc(n.textContent ?? "")}</span>`;
      if (
        emoji &&
        id.test(emoji) &&
        (!unicode ||
          (/^[a-f\d]{1,6}(?:-[a-f\d]{1,6}){0,15}$/i.test(unicode) &&
            unicode.split("-").every((part) => {
              const code = parseInt(part, 16);
              return code <= 0x10ffff && (code < 0xd800 || code > 0xdfff);
            })))
      )
        return `<span contenteditable="false" data-emoji="${esc(emoji)}"${unicode ? ` data-unicode="${esc(unicode.toLowerCase())}"` : ""}>${esc(namedEmoji(emoji, unicode))}</span>`;
    }
    if (tag === "font" && n.getAttribute("face")?.toLowerCase() === "monospace")
      return n.closest("pre")
        ? inner
        : `<font face="monospace">${inner}</font>`;
    if (tag === "br" || tag === "hr") return `<${tag}>`;
    if (tag === "a") {
      const href = n.getAttribute("href") ?? "";
      return safeHref(href) ? `<a href="${esc(href)}">${inner}</a>` : inner;
    }
    const normalized = /^h[1-6]$/.test(tag) ? "p" : tag;
    return [
      "p",
      "div",
      "strong",
      "b",
      "em",
      "i",
      "u",
      "s",
      "strike",
      "del",
      "code",
      "pre",
      "blockquote",
      "ol",
      "ul",
      "li",
    ].includes(normalized)
      ? `<${normalized}>${inner}</${normalized}>`
      : inner;
  };
  return Array.from(template.content.childNodes).map(convert).join("");
}

const RichRoot = TiptapNode.create({
  name: "richRoot",
  group: "block",
  content:
    "(paragraph | heading | bulletList | orderedList | blockquote | codeBlock | horizontalRule)+",
  defining: true,
  addAttributes() {
    return {
      blockId: {
        default: null,
        parseHTML: (element) => element.getAttribute("data-block-id"),
        renderHTML: (attrs) =>
          attrs.blockId ? { "data-block-id": attrs.blockId } : {},
      },
    };
  },
  parseHTML() {
    return [{ tag: "div[data-rich-root]" }];
  },
  renderHTML({ HTMLAttributes }) {
    return ["div", { ...HTMLAttributes, "data-rich-root": "" }, 0];
  },
});

const Token = TiptapNode.create<{ currentUserId?: string }>({
  name: "richToken",
  addOptions() {
    return { currentUserId: undefined };
  },
  group: "inline",
  inline: true,
  atom: true,
  selectable: false,
  addAttributes() {
    return {
      kind: { default: null },
      id: { default: null },
      unicode: { default: null },
      label: { default: "" },
    };
  },
  parseHTML() {
    return ["user", "channel", "emoji"].map((kind) => ({
      tag: `span[data-${kind}]`,
      getAttrs: (element) => {
        const el = element as HTMLElement;
        return {
          kind,
          id: el.getAttribute(`data-${kind}`),
          unicode: el.getAttribute("data-unicode"),
          label: el.textContent ?? "",
        };
      },
    }));
  },
  renderHTML({ node }) {
    const { kind, id, unicode, label } = node.attrs;
    return [
      "span",
      {
        [`data-${kind}`]: id,
        ...(kind === "user" && id === this.options.currentUserId
          ? { "data-self-mention": "" }
          : {}),
        ...(unicode ? { "data-unicode": unicode } : {}),
        contenteditable: "false",
      },
      label,
    ];
  },
  renderText({ node }) {
    return node.attrs.label;
  },
});

const InlineCode = Mark.create({
  name: "code",
  excludes: "",
  parseHTML() {
    return [{ tag: "code" }, { tag: 'font[face="monospace"]' }];
  },
  renderHTML() {
    return ["code", 0];
  },
});

const Quote = TiptapNode.create({
  name: "blockquote",
  group: "block",
  content: "inline*",
  defining: true,
  addAttributes() {
    return {
      border: {
        default: null,
        parseHTML: (e) => e.getAttribute("data-border"),
        renderHTML: (a) =>
          a.border == null ? {} : { "data-border": a.border },
      },
    };
  },
  parseHTML() {
    return [{ tag: "blockquote" }];
  },
  renderHTML({ HTMLAttributes }) {
    return ["blockquote", HTMLAttributes, 0];
  },
});
const Pre = TiptapNode.create({
  name: "codeBlock",
  group: "block",
  content: "inline*",
  marks: "_",
  defining: true,
  addAttributes() {
    return {
      border: {
        default: null,
        parseHTML: (e) => e.getAttribute("data-border"),
        renderHTML: (a) =>
          a.border == null ? {} : { "data-border": a.border },
      },
    };
  },
  parseHTML() {
    return [{ tag: "pre", preserveWhitespace: "full" }];
  },
  renderHTML({ HTMLAttributes }) {
    return ["pre", HTMLAttributes, 0];
  },
});
const Metadata = Extension.create({
  name: "richMetadata",
  addGlobalAttributes() {
    return [
      {
        types: ["heading"],
        attributes: {
          blockId: {
            default: null,
            parseHTML: (e) => e.getAttribute("data-block-id"),
            renderHTML: (a) =>
              a.blockId ? { "data-block-id": a.blockId } : {},
          },
          headerLevel: {
            default: null,
            parseHTML: (e) => e.getAttribute("data-header-level"),
            renderHTML: (a) =>
              a.headerLevel == null
                ? {}
                : { "data-header-level": a.headerLevel },
          },
          headerEmoji: {
            default: "",
            parseHTML: (e) => e.getAttribute("data-header-emoji") ?? "",
            renderHTML: (a) => ({ "data-header-emoji": a.headerEmoji }),
          },
        },
      },
      {
        types: ["horizontalRule"],
        attributes: {
          blockId: {
            default: null,
            parseHTML: (e) => e.getAttribute("data-block-id"),
            renderHTML: (a) =>
              a.blockId ? { "data-block-id": a.blockId } : {},
          },
        },
      },
      {
        types: ["bulletList", "orderedList"],
        attributes: {
          indent: {
            default: null,
            parseHTML: (e) => e.getAttribute("data-indent"),
            renderHTML: (a) =>
              a.indent == null ? {} : { "data-indent": a.indent },
          },
          border: {
            default: null,
            parseHTML: (e) => e.getAttribute("data-border"),
            renderHTML: (a) =>
              a.border == null ? {} : { "data-border": a.border },
          },
        },
      },
    ];
  },
});

type EmojiEntry = {
  id: string;
  name: string;
  keywords?: string[];
  skins: { native: string; unified: string }[];
};
const catalog = emojiData as unknown as {
  categories: { id: string; emojis: string[] }[];
  emojis: Record<string, EmojiEntry>;
};
const categoryNames: Record<string, string> = {
  people: "Smileys & People",
  nature: "Animals & Nature",
  foods: "Food & Drink",
  activity: "Activities",
  places: "Travel & Places",
  objects: "Objects",
  symbols: "Symbols",
  flags: "Flags",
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
  children,
  variant = "compose",
  describedBy,
}: Props) {
  const local = useRef<HTMLDivElement | null>(null);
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
  const current = useRef({ onChange, onSend, users, channels, disabled });
  current.current = { onChange, onSend, users, channels, disabled };
  const dialog = useRef<HTMLDialogElement>(null);
  const linkInput = useRef<HTMLInputElement>(null);
  const urlInput = useRef<HTMLInputElement>(null);
  const editorContainer = useRef<HTMLDivElement>(null);
  const dialogTitle = useId();
  const [active, setActive] = useState<Record<string, boolean>>({});
  const [toolbar, setToolbar] = useState(true);
  const [paragraph, setParagraph] = useState("p");
  const [menu, setMenu] = useState<"paragraph" | "emoji" | "mention" | null>(
    null,
  );
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("people");
  const [linkText, setLinkText] = useState("");
  const [linkUrl, setLinkUrl] = useState("");
  const [linkError, setLinkError] = useState("");
  const linkRange = useRef<{ from: number; to: number }>({ from: 1, to: 1 });
  const linkOpen = useRef<() => void>(() => {});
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
    ],
    content: blocks?.length
      ? blockHtml(blocks, users, channels)
      : `<p>${esc(text).replace(/\n/g, "<br>")}</p>`,
    editable: !disabled,
    editorProps: {
      attributes: editorAttributes,
      transformPastedHTML: (html) =>
        sanitize(html, current.current.users, current.current.channels),
      handleKeyDown: (view, event) => {
        if (event.isComposing || event.keyCode === 229) return false;
        if (
          event.metaKey &&
          event.shiftKey &&
          !event.altKey &&
          event.key.toLowerCase() === "u"
        ) {
          event.preventDefault();
          linkOpen.current();
          return true;
        }
        if (event.key === "Enter" && !event.shiftKey) {
          event.preventDefault();
          if (current.current.onSend) current.current.onSend();
          else if (!splitBlock(view.state, view.dispatch))
            view.dispatch(
              view.state.tr
                .replaceSelectionWith(
                  view.state.schema.nodes.hardBreak.create(),
                )
                .scrollIntoView(),
            );
          return true;
        }
        if (event.key === "Enter" && event.shiftKey) {
          event.preventDefault();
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
        blockquote: editor.isActive("blockquote"),
        pre: editor.isActive("codeBlock"),
      });
    },
    onUpdate: ({ editor }) => {
      const root = document.createElement("div");
      root.innerHTML = editor.getHTML();
      const result = fromDom(root);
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
        ? blockHtml(blocks, users, channels)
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
  useEffect(() => {
    editor?.setEditable(!disabled, false);
    if (disabled) {
      setMenu(null);
      dialog.current?.close();
    }
  }, [editor, disabled]);
  useEffect(() => {
    if (autoFocus && !disabled) editor?.commands.focus();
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
          : ["bold", "italic", "underline", "strikeThrough"].includes(cmd)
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
    which: "paragraph" | "emoji" | "mention",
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
        setSearch("");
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
      <EditorContent editor={editor} />
      {children}
      <div className="rich-actions composer-actions">
        {variant === "compose" && (
          <Unavailable name="Attach">
            <Icon name="plus" />
          </Unavailable>
        )}
        <button
          type="button"
          disabled={disabled}
          aria-label="Formatting"
          aria-pressed={toolbar}
          onClick={() => setToolbar(!toolbar)}
        >
          Aa
        </button>
        {picker("Emoji", "emoji", <Icon name="emoji" />)}
        {picker("Mention someone", "mention", "@")}
        <span className="rich-actions-end">{actions}</span>
      </div>
      {menu === "emoji" && (
        <div className="rich-picker" role="dialog" aria-label="Emoji">
          <input
            autoFocus
            aria-label="Emoji name"
            placeholder="Search all emoji"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <div className="rich-categories">
            {Object.entries(categoryNames).map(([id, title]) => (
              <button
                key={id}
                type="button"
                aria-label={title}
                aria-pressed={category === id}
                onClick={() => setCategory(id)}
              >
                {title}
              </button>
            ))}
          </div>
          <div className="rich-emoji-grid">
            {(search
              ? Object.values(catalog.emojis).filter((e) =>
                  `${e.id} ${e.name} ${(e.keywords ?? []).join(" ")}`
                    .toLowerCase()
                    .includes(search.toLowerCase()),
                )
              : (
                  catalog.categories.find((c) => c.id === category)?.emojis ??
                  []
                )
                  .map((id) => catalog.emojis[id])
                  .filter(Boolean)
            ).map((e) => (
              <button
                type="button"
                key={e.id}
                title={e.name}
                aria-label={e.name}
                onMouseDown={(event) => event.preventDefault()}
                onClick={() =>
                  insert(
                    `<span contenteditable="false" data-emoji="${esc(e.id)}" data-unicode="${esc(e.skins[0].unified.toLowerCase())}">${esc(e.skins[0].native)}</span>&nbsp;`,
                  )
                }
              >
                {e.skins[0].native}
              </button>
            ))}
          </div>
        </div>
      )}
      {menu === "mention" && (
        <div className="rich-picker" role="dialog" aria-label="Mention someone">
          <input
            autoFocus
            aria-label="Search members and channels"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          {[
            ...(users ?? []).map((x) => ({ item: x, kind: "user" as const })),
            ...(channels ?? []).map((x) => ({
              item: x,
              kind: "channel" as const,
            })),
          ].map(({ item, kind }) => {
            const id = (item as { id: string }).id;
            const name = itemLabel([item], id, kind === "user" ? "@" : "#");
            return name.toLowerCase().includes(search.toLowerCase()) ? (
              <button
                key={`${kind}-${id}`}
                type="button"
                onMouseDown={(e) => e.preventDefault()}
                onClick={() =>
                  insert(
                    `<span contenteditable="false" data-${kind}="${esc(id)}">${esc(name)}</span>&nbsp;`,
                  )
                }
              >
                {name}
              </button>
            ) : null;
          })}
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

// The editor's node types, and the shortcuts that format text while typing.
import {
  Node as TiptapNode,
  Mark,
  Extension,
  InputRule,
  markInputRule,
  textblockTypeInputRule,
} from "@tiptap/core";
import { emojiSkin, recordRecentEmoji, resolveEmoji } from "./emoji";
import { safeHref } from "./rich-text";

export const RichRoot = TiptapNode.create({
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

export const Token = TiptapNode.create<{ currentUserId?: string }>({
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
    return ["user", "channel", "emoji", "message", "broadcast"].map((kind) => ({
      tag: `span[data-${kind}]`,
      getAttrs: (element) => {
        const el = element as HTMLElement;
        if (
          kind === "message" &&
          !safeHref(el.getAttribute("data-message") ?? "")
        )
          return false;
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
        ...(kind === "message"
          ? { role: "link", "aria-roledescription": "Message link" }
          : {}),
        contenteditable: "false",
      },
      label,
    ];
  },
  renderText({ node }) {
    return node.attrs.kind === "message" ? node.attrs.id : node.attrs.label;
  },
});

export const InlineCode = Mark.create({
  name: "code",
  excludes: "",
  parseHTML() {
    return [{ tag: "code" }, { tag: 'font[face="monospace"]' }];
  },
  renderHTML() {
    return ["code", 0];
  },
});

export const Quote = TiptapNode.create({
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
export const Pre = TiptapNode.create({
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
export const Metadata = Extension.create({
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

// Slack-style markdown autoformat: *bold*, _italic_, ~strike~, `code`,
// "> " quote, "```" code block and :name: emoji. StarterKit's own bold/italic
// rules are disabled because their "*x*" means italic, not Slack's bold.
const inlineRule = (marker: string) => {
  const m = marker.replace(/[*~`]/g, "\\$&");
  return new RegExp(`(?:^|[\\s(])(${m}(?!\\s)([^${m}\\n]+?)(?<!\\s)${m})$`);
};
export const SlackInput = Extension.create({
  name: "slackInput",
  addInputRules() {
    const { marks, nodes } = this.editor.schema;
    return [
      markInputRule({ find: inlineRule("*"), type: marks.bold }),
      markInputRule({ find: inlineRule("_"), type: marks.italic }),
      markInputRule({ find: inlineRule("~"), type: marks.strike }),
      markInputRule({ find: inlineRule("`"), type: marks.code }),
      textblockTypeInputRule({ find: /^>\s$/, type: nodes.blockquote }),
      textblockTypeInputRule({ find: /^```$/, type: nodes.codeBlock }),
      new InputRule({
        find: /:([a-z0-9_+\-]+(?:::skin-tone-[2-6])?):$/,
        handler: ({ state, range, match }) => {
          if (state.selection.$from.parent.type.name === "codeBlock")
            return null;
          const found = resolveEmoji(match[1]);
          if (!found) return null;
          const skin = emojiSkin(found.entry, found.tone);
          recordRecentEmoji(found.entry.id);
          state.tr.replaceWith(
            range.from,
            range.to,
            nodes.richToken.create({
              kind: "emoji",
              id: found.entry.id,
              unicode: skin.unified.toLowerCase(),
              label: skin.native,
            }),
          );
        },
      }),
    ];
  },
});

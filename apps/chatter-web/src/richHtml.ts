// Turns message blocks into the HTML the editor shows, and back. Pasted and
// stored HTML is cleaned here: only known tags, links and tokens pass.
import { emojiSkin, preferredSkinTone, type EmojiEntry } from "./emoji";
import type { User, Channel, MessageLink } from "./api";
import { personName } from "./identity-display";
import {
  namedEmoji,
  isBroadcast,
  safeHref,
  type RichBlocks,
  type RichElement,
  type RichInline,
  type RichStyle,
} from "./rich-text";

export const esc = (s: string) =>
  s
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
const attrs = (b: { block_id?: string }) =>
  b.block_id ? ` data-block-id="${esc(b.block_id)}"` : "";
export function itemLabel(
  items: unknown[] | undefined,
  id: string,
  prefix: string,
) {
  const item = items?.find((x) => (x as { id?: string }).id === id) as
    | { name?: string; display_name?: string; real_name?: string }
    | undefined;
  if (prefix === "@")
    return prefix + (personName(item as User | undefined) || id);
  return prefix + (item?.display_name || item?.real_name || item?.name || id);
}
function inlineHtml(
  items: RichInline[],
  users?: User[],
  channels?: Channel[],
  messageLink?: MessageLink | null,
): string {
  return items
    .map((i) => {
      let s =
        i.type === "text"
          ? esc(i.text).replace(/\n/g, "<br>")
          : i.type === "link"
            ? messageLink?.permalink === i.url && safeHref(i.url)
              ? `<span contenteditable="false" data-message="${esc(i.url)}">${esc(messageLink.label)}</span>`
              : safeHref(i.url)
                ? `<a href="${esc(i.url)}">${esc(i.text ?? i.url)}</a>`
                : esc(i.text ?? i.url)
            : i.type === "user"
              ? `<span contenteditable="false" data-user="${esc(i.user_id)}">${esc(itemLabel(users, i.user_id, "@"))}</span>`
              : i.type === "channel"
                ? `<span contenteditable="false" data-channel="${esc(i.channel_id)}">${esc(itemLabel(channels, i.channel_id, "#"))}</span>`
                : i.type === "broadcast"
                  ? `<span contenteditable="false" data-broadcast="${esc(i.range)}">@${esc(i.range)}</span>`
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
export function blockHtml(
  blocks: RichBlocks,
  users?: User[],
  channels?: Channel[],
  messageLink?: MessageLink | null,
) {
  return blocks
    .map((b) =>
      b.type === "divider"
        ? `<hr${attrs(b)}>`
        : b.type === "header"
          ? `<h${b.level ?? 1}${attrs(b)} data-header-level="${b.level ?? ""}" data-header-emoji="${b.text.emoji === undefined ? "" : String(b.text.emoji)}">${esc(b.text.text)}</h${b.level ?? 1}>`
          : `<div data-rich-root${attrs(b)}>${b.elements.map((e) => (e.type === "rich_text_list" ? `<${e.style === "ordered" ? "ol" : "ul"}${e.indent === undefined ? "" : ` data-indent="${e.indent}"`}${e.border === undefined ? "" : ` data-border="${e.border}"`}>${e.elements.map((s) => `<li>${inlineHtml(s.elements, users, channels, messageLink)}</li>`).join("")}</${e.style === "ordered" ? "ol" : "ul"}>` : e.type === "rich_text_section" ? `<p>${inlineHtml(e.elements, users, channels, messageLink)}</p>` : e.type === "rich_text_quote" ? `<blockquote${e.border === undefined ? "" : ` data-border="${e.border}"`}>${inlineHtml(e.elements, users, channels, messageLink)}</blockquote>` : `<pre${e.border === undefined ? "" : ` data-border="${e.border}"`}>${inlineHtml(e.elements, users, channels, messageLink)}</pre>`)).join("")}</div>`,
    )
    .join("");
}
// Trailing blank lines are never sent (Slack trims them); the editor keeps
// them on screen so the caret can still move into a new line.
export function trimTrailingEmpty(blocks: RichBlocks): RichBlocks {
  const out = [...blocks];
  for (;;) {
    const last = out[out.length - 1];
    if (last?.type !== "rich_text") return out;
    const elements = [...last.elements];
    for (;;) {
      const tail = elements[elements.length - 1];
      if (
        tail?.type !== "rich_text_section" ||
        !tail.elements.every((i) => i.type === "text" && !i.text.trim())
      )
        break;
      elements.pop();
    }
    if (elements.length) {
      out[out.length - 1] = { ...last, elements };
      return out;
    }
    out.pop();
  }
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
    if (n.dataset.message && safeHref(n.dataset.message)) {
      push({ type: "link", url: n.dataset.message });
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
    if (isBroadcast(n.dataset.broadcast)) {
      push({ type: "broadcast", range: n.dataset.broadcast });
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
export function fromDom(root: HTMLElement): RichBlocks {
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
export function sanitize(
  html: string,
  users?: User[],
  channels?: Channel[],
): string {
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
      if (isBroadcast(n.dataset.broadcast))
        return `<span contenteditable="false" data-broadcast="${n.dataset.broadcast}">@${n.dataset.broadcast}</span>`;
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

// Emoji rich token HTML for an entry at the user's preferred skin tone.
export function emojiToken(entry: EmojiEntry, tone = preferredSkinTone()) {
  const skin = emojiSkin(entry, tone);
  return `<span contenteditable="false" data-emoji="${esc(entry.id)}" data-unicode="${esc(skin.unified.toLowerCase())}">${esc(skin.native)}</span>&nbsp;`;
}

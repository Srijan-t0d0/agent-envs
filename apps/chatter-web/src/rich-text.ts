import { emojiGlyph } from "./emoji";

export type RichStyle = Partial<
  Record<"bold" | "italic" | "underline" | "strike" | "code", boolean>
>;
export type RichInline =
  | { type: "text"; text: string; style?: RichStyle }
  | { type: "link"; url: string; text?: string; style?: RichStyle }
  | { type: "user"; user_id: string; style?: RichStyle }
  | { type: "channel"; channel_id: string; style?: RichStyle }
  | { type: "emoji"; name: string; unicode?: string; style?: RichStyle }
  | { type: "broadcast"; range: BroadcastRange; style?: RichStyle };
export type BroadcastRange = "here" | "channel" | "everyone";
export const BROADCASTS: { range: BroadcastRange; description: string }[] = [
  { range: "channel", description: "Notify everyone in this channel." },
  { range: "here", description: "Notify every online member in this channel." },
  { range: "everyone", description: "Notify everyone in your workspace." },
];
export const isBroadcast = (v: unknown): v is BroadcastRange =>
  v === "here" || v === "channel" || v === "everyone";
export type RichSection = { type: "rich_text_section"; elements: RichInline[] };
export type RichElement =
  | RichSection
  | {
      type: "rich_text_quote" | "rich_text_preformatted";
      elements: RichInline[];
      border?: number;
    }
  | {
      type: "rich_text_list";
      style: "ordered" | "bullet";
      elements: RichSection[];
      indent?: number;
      border?: number;
    };
export type RichBlock =
  | { type: "rich_text"; elements: RichElement[]; block_id?: string }
  | {
      type: "header";
      text: { type: "plain_text"; text: string; emoji?: boolean };
      level?: 1 | 2 | 3;
      block_id?: string;
    }
  | { type: "divider"; block_id?: string };
export type RichBlocks = RichBlock[];

export function containsMessageLink(
  text: string,
  blocks: RichBlocks | null | undefined,
  url: string,
): boolean {
  const literal = new RegExp(
    `(?<![\\w/])${url.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![\\w/?#=&.%+-])`,
  );
  const contains = (node: unknown): boolean => {
    if (Array.isArray(node)) return node.some(contains);
    if (!node || typeof node !== "object") return false;
    const value = node as Record<string, unknown>;
    if (value.type === "link") return value.url === url;
    if (value.type === "text" || value.type === "plain_text")
      return typeof value.text === "string" && literal.test(value.text);
    return contains(value.elements);
  };
  return blocks != null ? contains(blocks) : literal.test(text);
}

export function safeHref(url: string): boolean {
  try {
    if (/[\s\u0000-\u001f\u007f-\u009f<>|]/u.test(url)) return false;
    const parsed = new URL(url);
    return (
      /^(https?:|mailto:)$/.test(parsed.protocol) &&
      (parsed.protocol === "mailto:" ? !!parsed.pathname : !!parsed.host)
    );
  } catch {
    return false;
  }
}

export function parseBlocks(value: unknown): RichBlocks | null {
  if (value == null) return null;
  let count = 0;
  let size = 0;
  const keys = (o: Record<string, unknown>, allowed: string[]) => {
    if (Object.keys(o).some((key) => !allowed.includes(key)))
      throw new Error("Invalid rich field");
  };
  const obj = (v: unknown): Record<string, unknown> => {
    if (!v || typeof v !== "object" || Array.isArray(v) || ++count > 2000)
      throw new Error("Invalid rich blocks");
    return v as Record<string, unknown>;
  };
  const str = (v: unknown): string => {
    if (typeof v !== "string") throw new Error("Invalid rich text");
    size += [...v].length;
    if (
      size > 40000 ||
      /[\u0000-\u0008\u000b-\u001f\u007f-\u009f]|[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]/u.test(
        v,
      )
    )
      throw new Error("Invalid rich text");
    return v;
  };
  const arr = (v: unknown): unknown[] => {
    if (!Array.isArray(v) || v.length > 1000)
      throw new Error("Invalid rich array");
    return v;
  };
  const inline = (v: unknown): RichInline => {
    const o = obj(v);
    const allowed: Record<string, string[]> = {
      text: ["text"],
      link: ["url", "text"],
      user: ["user_id"],
      channel: ["channel_id"],
      emoji: ["name", "unicode"],
      broadcast: ["range"],
    };
    if (typeof o.type !== "string" || !allowed[o.type])
      throw new Error("Invalid rich inline");
    keys(o, ["type", "style", ...allowed[o.type]]);
    const identifier = (v: unknown) => {
      const s = str(v);
      if (!/^[A-Za-z0-9_+\-]+$/.test(s)) throw new Error("Invalid identifier");
      return s;
    };
    const style: RichStyle = {};
    if (o.style !== undefined) {
      if (!o.style || typeof o.style !== "object" || Array.isArray(o.style))
        throw new Error("Invalid style");
      const s = o.style as Record<string, unknown>;
      keys(s, ["bold", "italic", "underline", "strike", "code"]);
      for (const key of [
        "bold",
        "italic",
        "underline",
        "strike",
        "code",
      ] as const) {
        if (s[key] !== undefined) {
          if (typeof s[key] !== "boolean")
            throw new Error("Invalid rich style");
          style[key] = s[key];
        }
      }
    }
    const styles = o.style === undefined ? {} : { style };
    switch (o.type) {
      case "text":
        return { type: "text", text: str(o.text), ...styles };
      case "link": {
        const url = str(o.url);
        if (!safeHref(url)) throw new Error("Unsafe link");
        return {
          type: "link",
          url,
          ...(o.text === undefined ? {} : { text: str(o.text) }),
          ...styles,
        };
      }
      case "user":
        return { type: "user", user_id: identifier(o.user_id), ...styles };
      case "broadcast":
        if (!isBroadcast(o.range)) throw new Error("Invalid broadcast");
        return { type: "broadcast", range: o.range, ...styles };
      case "channel":
        return {
          type: "channel",
          channel_id: identifier(o.channel_id),
          ...styles,
        };
      case "emoji": {
        const unicode = o.unicode === undefined ? undefined : str(o.unicode);
        if (
          unicode !== undefined &&
          (!/^[a-f\d]{1,6}(?:-[a-f\d]{1,6}){0,15}$/i.test(unicode) ||
            unicode.split("-").some((part) => {
              const n = parseInt(part, 16);
              return n > 0x10ffff || (n >= 0xd800 && n <= 0xdfff);
            }))
        )
          throw new Error("Invalid emoji");
        return {
          type: "emoji",
          name: identifier(o.name),
          ...(unicode === undefined ? {} : { unicode }),
          ...styles,
        };
      }
      default:
        throw new Error("Invalid rich inline");
    }
  };
  const section = (v: unknown): RichSection => {
    const o = obj(v);
    if (o.type !== "rich_text_section") throw new Error("Invalid section");
    keys(o, ["type", "elements"]);
    return { type: "rich_text_section", elements: arr(o.elements).map(inline) };
  };
  const num = (v: unknown): number => {
    if (typeof v !== "number" || !Number.isInteger(v) || v < 0 || v > 20)
      throw new Error("Invalid rich number");
    return v;
  };
  const element = (v: unknown): RichElement => {
    const o = obj(v);
    keys(
      o,
      o.type === "rich_text_list"
        ? ["type", "elements", "style", "indent", "border"]
        : o.type === "rich_text_section"
          ? ["type", "elements"]
          : ["type", "elements", "border"],
    );
    if (o.type === "rich_text_section")
      return {
        type: "rich_text_section",
        elements: arr(o.elements).map(inline),
      };
    if (o.type === "rich_text_quote" || o.type === "rich_text_preformatted")
      return {
        type: o.type,
        elements: arr(o.elements).map(inline),
        ...(o.border === undefined ? {} : { border: num(o.border) }),
      };
    if (
      o.type === "rich_text_list" &&
      (o.style === "ordered" || o.style === "bullet")
    )
      return {
        type: o.type,
        style: o.style,
        elements: arr(o.elements).map(section),
        ...(o.indent === undefined ? {} : { indent: num(o.indent) }),
        ...(o.border === undefined ? {} : { border: num(o.border) }),
      };
    throw new Error("Invalid rich element");
  };
  if (!Array.isArray(value) || value.length > 100)
    throw new Error("Invalid rich blocks");
  return value.map((v) => {
    const o = obj(v);
    keys(
      o,
      o.type === "rich_text"
        ? ["type", "elements", "block_id"]
        : o.type === "header"
          ? ["type", "text", "level", "block_id"]
          : ["type", "block_id"],
    );
    const blockId = o.block_id === undefined ? undefined : str(o.block_id);
    if (
      blockId !== undefined &&
      (!blockId ||
        [...blockId].length > 255 ||
        /[\u0000-\u001f\u007f-\u009f]/u.test(blockId))
    )
      throw new Error("Invalid block id");
    const id = blockId === undefined ? {} : { block_id: blockId };
    if (o.type === "divider") return { type: "divider", ...id };
    if (o.type === "rich_text")
      return {
        type: "rich_text",
        elements: arr(o.elements).map(element),
        ...id,
      };
    if (
      o.type === "header" &&
      (o.level === undefined || o.level === 1 || o.level === 2 || o.level === 3)
    ) {
      const t = obj(o.text);
      keys(t, ["type", "text", "emoji"]);
      if (
        t.type !== "plain_text" ||
        (t.emoji !== undefined && typeof t.emoji !== "boolean")
      )
        throw new Error("Invalid header");
      return {
        type: "header",
        ...(o.level === undefined ? {} : { level: o.level }),
        text: {
          type: "plain_text",
          text: str(t.text),
          ...(t.emoji === undefined ? {} : { emoji: t.emoji }),
        },
        ...id,
      };
    }
    throw new Error("Invalid rich block");
  });
}

function stable(v: unknown): string {
  if (Array.isArray(v)) return `[${v.map(stable).join(",")}]`;
  if (v && typeof v === "object")
    return `{${Object.entries(v)
      .filter(([, x]) => x !== undefined)
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([k, x]) => `${JSON.stringify(k)}:${stable(x)}`)
      .join(",")}}`;
  return JSON.stringify(v) ?? "null";
}
export function sameBlocks(
  a: RichBlocks | null | undefined,
  b: RichBlocks | null | undefined,
): boolean {
  return stable(a ?? null) === stable(b ?? null);
}
export function emojiChar(unicode?: string): string {
  try {
    return unicode
      ? String.fromCodePoint(...unicode.split("-").map((x) => parseInt(x, 16)))
      : "";
  } catch {
    return "";
  }
}
export function namedEmoji(name: string, unicode?: string): string {
  return emojiChar(unicode) || emojiGlyph(name) || `:${name}:`;
}
export function inlineText(e: RichInline): string {
  switch (e.type) {
    case "text":
      return e.text;
    case "link":
      return e.text ?? e.url;
    case "user":
      return `@${e.user_id}`;
    case "channel":
      return `#${e.channel_id}`;
    case "emoji":
      return namedEmoji(e.name, e.unicode);
    case "broadcast":
      return `@${e.range}`;
  }
}
export function plainText(
  blocks: RichBlocks,
  names?: { user(id: string): string; channel(id: string): string },
): string {
  // Previews pass names so mentions read as @name / #channel, not raw ids.
  const text = (e: RichInline) =>
    names && e.type === "user"
      ? names.user(e.user_id)
      : names && e.type === "channel"
        ? names.channel(e.channel_id)
        : inlineText(e);
  return blocks
    .map((b) =>
      b.type === "divider"
        ? ""
        : b.type === "header"
          ? b.text.text
          : b.elements
              .map((e) =>
                e.type === "rich_text_list"
                  ? e.elements
                      .map((s) => s.elements.map(text).join(""))
                      .join("\n")
                  : e.elements.map(text).join(""),
              )
              .join("\n"),
    )
    .join("\n");
}
export function hasRichContent(
  text: string,
  blocks?: RichBlocks | null,
): boolean {
  return (
    !!text.trim() ||
    !!blocks?.some(
      (b) =>
        b.type === "divider" ||
        (b.type === "header"
          ? !!b.text.text.trim()
          : b.elements.some((e) =>
              e.type === "rich_text_list"
                ? e.elements.some((s) =>
                    s.elements.some((i) => !!inlineText(i).trim()),
                  )
                : e.elements.some((i) => !!inlineText(i).trim()),
            )),
    )
  );
}

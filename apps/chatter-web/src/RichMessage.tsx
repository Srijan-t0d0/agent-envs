import { Fragment, useState, type ReactNode } from "react";
import type { User, Channel, MessageLink, MessageTarget } from "./api";
import { Icon } from "./icons";
import { emojify } from "./emoji";
import {
  namedEmoji,
  inlineText,
  safeHref,
  type RichBlocks,
  type RichInline,
} from "./rich-text";
import "./rich-text.css";
import { personName } from "./identity-display";

type Props = {
  text: string;
  blocks?: RichBlocks | null;
  users?: User[];
  channels?: Channel[];
  currentUserId?: string;
  onUser?: (id: string) => void;
  onChannel?: (id: string) => void;
  messageLink?: MessageLink | null;
  onMessageLink?: (target: MessageTarget, opener: HTMLButtonElement) => void;
};
function label(
  items: unknown[] | undefined,
  id: string,
  prefix: string,
): string {
  const item = items?.find((x) => (x as { id?: string }).id === id) as
    | { name?: string; display_name?: string; real_name?: string }
    | undefined;
  if (prefix === "@")
    return prefix + (personName(item as User | undefined) || id);
  return prefix + (item?.display_name || item?.real_name || item?.name || id);
}
function CodeBlock({ text }: { text: string }) {
  const [status, setStatus] = useState<"idle" | "copied" | "error">("idle");
  return (
    <div className="rich-code-block">
      <pre>{text}</pre>
      <button
        type="button"
        aria-label="Copy code"
        title={status === "copied" ? "Copied" : "Copy code"}
        onClick={() => {
          void Promise.resolve()
            .then(() => navigator.clipboard.writeText(text))
            .then(
              () => setStatus("copied"),
              () => setStatus("error"),
            );
        }}
      >
        <Icon name="copy" />
      </button>
      <span role="status" className="sr-only">
        {status === "copied"
          ? "Code copied"
          : status === "error"
            ? "Unable to copy code"
            : ""}
      </span>
    </div>
  );
}
export function RichMessage({
  text,
  blocks,
  users,
  channels,
  currentUserId,
  onUser,
  onChannel,
  messageLink,
  onMessageLink,
}: Props) {
  if (!blocks?.length)
    return <span className="rich-legacy">{emojify(text)}</span>;
  const inline = (items: RichInline[]): ReactNode =>
    items.map((item, index) => {
      let node: ReactNode;
      switch (item.type) {
        case "text":
          node = item.style?.code ? item.text : emojify(item.text);
          break;
        case "link":
          node =
            messageLink && item.url === messageLink.permalink ? (
              onMessageLink ? (
                <button
                  type="button"
                  role="link"
                  aria-roledescription="Message link"
                  className="rich-mention"
                  onClick={(event) =>
                    onMessageLink(
                      {
                        channel: messageLink.source_channel,
                        ts: messageLink.source_ts,
                        thread_ts: messageLink.source_thread_ts,
                      },
                      event.currentTarget,
                    )
                  }
                >
                  {messageLink.label}
                </button>
              ) : (
                <span>{messageLink.label}</span>
              )
            ) : safeHref(item.url) ? (
              <a href={item.url} target="_blank" rel="noopener noreferrer">
                {item.text ?? item.url}
              </a>
            ) : (
              (item.text ?? item.url)
            );
          break;
        case "user":
          node = onUser ? (
            <button
              type="button"
              className="rich-mention"
              data-self-mention={
                item.user_id === currentUserId ? "" : undefined
              }
              onClick={() => onUser(item.user_id)}
            >
              {label(users, item.user_id, "@")}
            </button>
          ) : (
            <span
              className="rich-mention"
              data-self-mention={
                item.user_id === currentUserId ? "" : undefined
              }
            >
              {label(users, item.user_id, "@")}
            </span>
          );
          break;
        case "channel":
          node = onChannel ? (
            <button
              type="button"
              className="rich-mention"
              onClick={() => onChannel(item.channel_id)}
            >
              {label(channels, item.channel_id, "#")}
            </button>
          ) : (
            <span className="rich-mention">
              {label(channels, item.channel_id, "#")}
            </span>
          );
          break;
        case "emoji":
          node = namedEmoji(item.name, item.unicode);
          break;
        case "broadcast":
          node = (
            <span
              className="rich-mention rich-broadcast"
              data-broadcast={item.range}
            >
              @{item.range}
            </span>
          );
          break;
      }
      if (item.style?.code) node = <code>{node}</code>;
      if (item.style?.strike) node = <s>{node}</s>;
      if (item.style?.underline) node = <u>{node}</u>;
      if (item.style?.italic) node = <em>{node}</em>;
      if (item.style?.bold) node = <strong>{node}</strong>;
      return <Fragment key={index}>{node}</Fragment>;
    });
  return (
    <div className="rich-message">
      {blocks.map((block, index) => (
        <div className="rich-block" key={block.block_id ?? index}>
          {block.type === "divider" ? (
            <hr />
          ) : block.type === "header" ? (
            (block.level ?? 1) === 1 ? (
              <h1>{block.text.text}</h1>
            ) : block.level === 2 ? (
              <h2>{block.text.text}</h2>
            ) : (
              <h3>{block.text.text}</h3>
            )
          ) : (
            block.elements.map((element, i) =>
              element.type === "rich_text_list" ? (
                element.style === "ordered" ? (
                  <ol key={i}>
                    {element.elements.map((s, j) => (
                      <li key={j}>{inline(s.elements)}</li>
                    ))}
                  </ol>
                ) : (
                  <ul key={i}>
                    {element.elements.map((s, j) => (
                      <li key={j}>{inline(s.elements)}</li>
                    ))}
                  </ul>
                )
              ) : element.type === "rich_text_quote" ? (
                <blockquote key={i}>{inline(element.elements)}</blockquote>
              ) : element.type === "rich_text_preformatted" ? (
                <CodeBlock
                  key={i}
                  text={element.elements.map(inlineText).join("")}
                />
              ) : (
                <div key={i}>{inline(element.elements)}</div>
              ),
            )
          )}
        </div>
      ))}
    </div>
  );
}

import { useRef, useState } from "react";
import {
  ApiRejection,
  deleteMessage,
  loadReplies,
  updateMessage,
  type Message,
} from "./api";
import type { MessageMutation } from "./MessageEditor";
import { messageKey } from "./messageKey";
import { containsMessageLink, type RichBlocks } from "./rich-text";

/** Owns messages edited or deleted in this session, and the reply counts of thread parents. */
export function useMessageEdits() {
  const [messagePatches, setMessagePatches] = useState<
    Record<string, Message | null>
  >({});
  const [messageMutations, setMessageMutations] = useState<
    Record<string, MessageMutation>
  >({});
  const [messageEpoch, setMessageEpoch] = useState(0);
  const [threadParents, setThreadParents] = useState<Record<string, Message>>(
    {},
  );
  const messageLocks = useRef(new Set<string>());
  const messageVersion = useRef(0);
  const messageVersions = useRef<Record<string, number>>({});
  const messageMutationsRef = useRef(messageMutations);
  messageMutationsRef.current = messageMutations;
  /** The message as last edited here; null when it was deleted here. */
  function resolve(channel: string, message: Message): Message | null {
    if (message.deleted) return message;
    const key = messageKey(channel, message.ts);
    if (!Object.hasOwn(messagePatches, key)) return message;
    const patch = messagePatches[key];
    if (!patch) return null;
    if (patch.deleted) {
      const count = threadParents[key]?.reply_count ?? patch.reply_count;
      return count ? { ...patch, reply_count: count } : null;
    }
    return {
      ...message,
      text: patch.text,
      blocks: patch.blocks ?? null,
      edited: patch.edited,
      ...(Object.hasOwn(patch, "forward_snapshot")
        ? {
            forward_snapshot:
              patch.forward_snapshot &&
              message.forward_snapshot &&
              patch.forward_snapshot.channel ===
                message.forward_snapshot.channel &&
              patch.forward_snapshot.ts === message.forward_snapshot.ts
                ? {
                    ...patch.forward_snapshot,
                    label: message.forward_snapshot.label,
                    origin_deleted:
                      patch.forward_snapshot.origin_deleted ||
                      message.forward_snapshot.origin_deleted,
                  }
                : patch.forward_snapshot,
          }
        : {}),
      ...(Object.hasOwn(patch, "message_link")
        ? {
            message_link:
              patch.message_link &&
              message.message_link?.permalink === patch.message_link.permalink
                ? { ...patch.message_link, label: message.message_link.label }
                : patch.message_link,
          }
        : {}),
    };
  }
  /** Saves new text, or deletes the message when text is left out. */
  async function change(
    channel: string,
    message: Message,
    text?: string,
    blocks: RichBlocks | null = null,
    removeForward = false,
  ): Promise<boolean> {
    if (message.deleted) return false;
    const key = messageKey(channel, message.ts);
    if (messageLocks.current.has(key) || messageMutations[key]?.unknown)
      return false;
    messageLocks.current.add(key);
    messageVersion.current++;
    messageVersions.current[key] = (messageVersions.current[key] ?? 0) + 1;
    setMessageMutations((old) => ({ ...old, [key]: { pending: true } }));
    try {
      const updated =
        text === undefined
          ? (await deleteMessage(channel, message.ts), null)
          : await updateMessage(
              channel,
              message.ts,
              text,
              blocks,
              removeForward,
            );
      setMessagePatches((old) => ({
        ...old,
        [key]: updated
          ? {
              ...message,
              ...updated,
              message_link: Object.hasOwn(updated, "message_link")
                ? updated.message_link
                : message.message_link &&
                    containsMessageLink(
                      updated.text,
                      updated.blocks,
                      message.message_link.permalink,
                    )
                  ? {
                      ...message.message_link,
                      ...(removeForward
                        ? { preview_enabled: false, preview: null }
                        : {}),
                    }
                  : null,
            }
          : message.thread_ts && message.thread_ts !== message.ts
            ? null
            : (message.reply_count ?? 0) > 0
              ? {
                  deleted: true,
                  ts: message.ts,
                  thread_ts: message.ts,
                  reply_count: message.reply_count!,
                }
              : null,
      }));
      if (!updated && message.thread_ts && message.thread_ts !== message.ts) {
        const parentKey = messageKey(channel, message.thread_ts);
        setThreadParents((old) => {
          const parent = old[parentKey];
          if (!parent) return old;
          const count = Math.max(0, (parent.reply_count ?? 0) - 1);
          return { ...old, [parentKey]: { ...parent, reply_count: count } };
        });
      }
      setMessageMutations((old) => ({ ...old, [key]: {} }));
      setMessageEpoch((n) => n + 1);
      return true;
    } catch (reason) {
      const rejected = reason instanceof ApiRejection;
      setMessageMutations((old) => ({
        ...old,
        [key]: rejected
          ? { error: `Action rejected: ${reason.message}.` }
          : {
              unknown: true,
              error:
                "Message outcome unknown. Reload and check before trying again; it may have been saved.",
            },
      }));
      return false;
    } finally {
      messageLocks.current.delete(key);
    }
  }
  function rememberParent(channel: string, parent: Message) {
    const key = messageKey(channel, parent.ts);
    setThreadParents((previous) => {
      return { ...previous, [key]: parent };
    });
  }
  /** Counts a confirmed reply now, then reads the thread for the server's count. */
  function countReply(channel: string, threadTs: string) {
    // A delayed or failed follow-up read must not leave a stale count, so
    // older follow-ups are invalidated.
    const version = ++messageVersion.current;
    const parentKey = messageKey(channel, threadTs);
    setThreadParents((old) => {
      const parent = old[parentKey];
      if (!parent) return old;
      return {
        ...old,
        [parentKey]: { ...parent, reply_count: (parent.reply_count ?? 0) + 1 },
      };
    });
    void loadReplies(channel, threadTs)
      .then((page) => {
        if (version !== messageVersion.current) return;
        const parent = page.messages.find((message) => message.ts === threadTs);
        if (parent) rememberParent(channel, parent);
      })
      .catch(() => {});
  }
  /** Call before reading a message: apply() keeps the read only if no edit happened meanwhile. */
  function beginRead(channel: string, ts: string) {
    const key = messageKey(channel, ts);
    const originalPatch = messagePatches[key];
    const version = messageVersions.current[key] ?? 0;
    const wasLocked =
      messageLocks.current.has(key) ||
      Boolean(messageMutationsRef.current[key]?.unknown);
    return {
      apply(root: Message, stillCurrent: () => boolean) {
        if (wasLocked) return;
        setMessagePatches((old) => {
          if (
            !stillCurrent() ||
            old[key] !== originalPatch ||
            messageLocks.current.has(key) ||
            messageMutationsRef.current[key]?.unknown ||
            (messageVersions.current[key] ?? 0) !== version
          )
            return old;
          return {
            ...old,
            [key]: root.deleted
              ? root
              : { ...root, forward_snapshot: root.forward_snapshot ?? null },
          };
        });
      },
    };
  }
  return {
    epoch: messageEpoch,
    resolve,
    change,
    mutation: (channel: string, ts: string) =>
      messageMutations[messageKey(channel, ts)],
    threadParent: (channel: string, ts: string) =>
      threadParents[messageKey(channel, ts)],
    rememberParent,
    countReply,
    beginRead,
  };
}

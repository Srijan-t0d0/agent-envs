import { useRef, useState } from "react";
import type { Message } from "./api";
import { messageKey } from "./messageKey";
import { hasRichContent, type RichBlocks } from "./rich-text";
import type { useAttachments } from "./useAttachments";
import type { useDrafts } from "./useDrafts";
import type { useMessageEdits } from "./useMessageEdits";

export type ComposeState = {
  draft: string;
  blocks: RichBlocks | null;
  pending: boolean;
  error: string;
  confirmed: Message[];
};
export const emptyComposer: ComposeState = {
  draft: "",
  blocks: null,
  pending: false,
  error: "",
  confirmed: [],
};

/**
 * Owns what every composer is doing: sending, its error, and the messages it
 * posted. A channel's composer is keyed by its id, a thread's by messageKey.
 */
export function useComposers({
  drafts,
  attachments,
  edits,
}: {
  drafts: ReturnType<typeof useDrafts>;
  attachments: ReturnType<typeof useAttachments>;
  edits: ReturnType<typeof useMessageEdits>;
}) {
  const [composers, setComposers] = useState<Record<string, ComposeState>>({});
  const pending = useRef(new Set<string>());
  function patch(key: string, change: Partial<ComposeState>) {
    setComposers((previous) => ({
      ...previous,
      [key]: { ...(previous[key] ?? emptyComposer), ...change },
    }));
  }
  /** Shows a posted message until the history that contains it is read. */
  function confirm(key: string, posted: Message) {
    setComposers((previous) => {
      const current = previous[key] ?? emptyComposer;
      return {
        ...previous,
        [key]: {
          ...current,
          confirmed: [
            ...current.confirmed.filter((message) => message.ts !== posted.ts),
            posted,
          ],
        },
      };
    });
  }
  async function send(channel: string, threadTs?: string) {
    const key = threadTs ? messageKey(channel, threadTs) : channel;
    const state = {
      ...(composers[key] ?? emptyComposer),
      draft: drafts.get(channel, threadTs).text,
      blocks: drafts.get(channel, threadTs).blocks,
    };
    const pendingFiles = attachments.pendingFor(key);
    const ready = pendingFiles.filter(
      (item) => item.status === "ready" && item.file,
    );
    if (pendingFiles.some((item) => item.status === "uploading")) return;
    if (
      (!hasRichContent(state.draft, state.blocks) && !ready.length) ||
      pending.current.has(key)
    )
      return;
    pending.current.add(key);
    patch(key, { pending: true, error: "" });
    try {
      const posted = await drafts.send(
        channel,
        state.draft,
        threadTs,
        state.blocks,
        ready.map((item) => item.file!.id),
      );
      if (ready.length) attachments.dropSent(key, ready);
      if (threadTs) edits.countReply(channel, threadTs);
      setComposers((previous) => {
        const current = previous[key] ?? emptyComposer;
        return {
          ...previous,
          [key]: {
            ...current,
            pending: false,
            error: "",
            draft: current.draft === state.draft ? "" : current.draft,
            confirmed: [
              ...current.confirmed.filter((m) => m.ts !== posted.ts),
              posted,
            ],
          },
        };
      });
    } catch (reason: unknown) {
      const detail =
        reason instanceof Error ? reason.message : "Connection interrupted.";
      patch(key, {
        pending: false,
        error: `Send not confirmed: ${detail}. Your draft is kept. ${threadTs ? "Reload or reopen this thread and check its replies" : "Check channel history"} before trying again; the message may already have been saved.`,
      });
    } finally {
      pending.current.delete(key);
    }
  }
  return {
    state: (key: string) => composers[key] ?? emptyComposer,
    patch,
    confirm,
    send,
    // One action at a time per composer, checked without waiting for a render.
    isLocked: (key: string) => pending.current.has(key),
    lock: (key: string) => {
      pending.current.add(key);
    },
    unlock: (key: string) => {
      pending.current.delete(key);
    },
  };
}

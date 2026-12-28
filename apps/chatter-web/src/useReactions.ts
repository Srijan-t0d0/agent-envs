import { useEffect, useRef, useState } from "react";
import {
  ApiRejection,
  loadReplies,
  mutateReaction,
  type Channel,
  type Message,
  type Reaction,
  type Workspace,
} from "./api";
import { messageKey } from "./messageKey";
import type { ReactionControls } from "./Reactions";

/** Owns the reactions changed in this session, shared by the channel and thread views. */
export function useReactions(workspace: Workspace | undefined) {
  const [reactionState, setReactionState] = useState<
    Record<
      string,
      {
        reactions?: Reaction[];
        pending?: boolean;
        error?: string;
        recover?: boolean;
      }
    >
  >({});
  const reactionLocks = useRef(new Set<string>());
  const reactionEpoch = useRef(0);
  const reactionVersions = useRef<Record<string, number>>({});
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  function patchReaction(
    key: string,
    patch: Partial<(typeof reactionState)[string]>,
  ) {
    if (alive.current)
      setReactionState((previous) => ({
        ...previous,
        [key]: { ...previous[key], ...patch },
      }));
  }
  /** Takes in reactions from a read that began at `started`, unless a newer change won. */
  function observe(channel: string, messages: Message[], started: number) {
    setReactionState((previous) => {
      const next = { ...previous };
      for (const message of messages) {
        const key = messageKey(channel, message.ts);
        const state = previous[key];
        if (
          state &&
          !state.pending &&
          !state.recover &&
          (reactionVersions.current[key] ?? 0) <= started
        )
          next[key] = {
            ...state,
            reactions: message.deleted ? [] : (message.reactions ?? []),
          };
      }
      return next;
    });
  }
  async function refreshReaction(channel: string, ts: string) {
    let cursor = "";
    const seen = new Set<string>();
    do {
      const page = await loadReplies(channel, ts, cursor);
      const target = page.messages.find((row) => row.ts === ts);
      if (target) {
        reactionVersions.current[messageKey(channel, ts)] =
          ++reactionEpoch.current;
        patchReaction(messageKey(channel, ts), {
          reactions: target.deleted ? [] : (target.reactions ?? []),
          pending: false,
          error: "",
          recover: false,
        });
        return;
      }
      cursor = page.nextCursor;
      if (cursor && seen.has(cursor))
        throw new Error("The server repeated a thread page.");
      seen.add(cursor);
    } while (cursor);
    throw new Error("Message not found in thread.");
  }
  async function recoverReaction(channel: string, ts: string) {
    const key = messageKey(channel, ts);
    if (reactionLocks.current.has(key)) return;
    reactionLocks.current.add(key);
    patchReaction(key, { pending: true });
    try {
      await refreshReaction(channel, ts);
    } catch {
      patchReaction(key, {
        pending: false,
        recover: true,
        error:
          "Could not refresh reaction. Reload or refresh before changing it.",
      });
    } finally {
      reactionLocks.current.delete(key);
    }
  }
  async function toggleReaction(
    channel: string,
    ts: string,
    name: string,
    owned: boolean,
  ) {
    const key = messageKey(channel, ts);
    if (reactionLocks.current.has(key) || reactionState[key]?.recover) return;
    reactionLocks.current.add(key);
    reactionVersions.current[key] = ++reactionEpoch.current;
    patchReaction(key, { pending: true, error: "" });
    let confirmed = false;
    try {
      await mutateReaction(channel, ts, name, owned);
      confirmed = true;
      await refreshReaction(channel, ts);
    } catch (reason) {
      reactionVersions.current[key] = ++reactionEpoch.current;
      if (!confirmed && reason instanceof ApiRejection)
        patchReaction(key, {
          pending: false,
          error: `Reaction rejected: ${reason.message}.`,
          recover: false,
        });
      else
        patchReaction(key, {
          pending: false,
          recover: true,
          error: confirmed
            ? "Reaction saved, but refresh failed. Refresh or reload to see it."
            : "Reaction outcome unknown. Refresh or reload before trying again; it may have been saved.",
        });
    } finally {
      reactionLocks.current.delete(key);
    }
  }
  function controls(channel: Channel, message: Message): ReactionControls {
    const state = reactionState[messageKey(channel.id, message.ts)];
    return {
      reactions: message.deleted
        ? []
        : (state?.reactions ?? message.reactions ?? []),
      names: workspace?.emojiNames ?? [],
      userId: workspace?.userId ?? "",
      disabled: !channel.is_member || channel.is_archived,
      pending: Boolean(state?.pending),
      error: state?.error,
      recover: state?.recover,
      onToggle: (name, owned) =>
        void toggleReaction(channel.id, message.ts, name, owned),
      onRefresh: () => void recoverReaction(channel.id, message.ts),
    };
  }
  return { controls, observe, readEpoch: () => reactionEpoch.current };
}

import { useEffect, useRef, useState, type RefObject } from "react";
import { ApiRejection, openDm } from "./api";
import type { useComposeDrafts } from "./useComposeDrafts";

/** Names what a new message is addressed to: one conversation, or a set of people. */
export function recipientTargetKey(users: string[], channel?: string): string {
  return channel ? `channel:${channel}` : JSON.stringify([...users].sort());
}

/** Owns which existing conversation the recipients of a new message lead to. */
export function useRecipientPreview({
  picking,
  composeId,
  composeDrafts,
  navigationGeneration,
  onError,
}: {
  picking: boolean;
  composeId: string;
  composeDrafts: ReturnType<typeof useComposeDrafts>;
  /** Counts navigations: a late answer must not change a view the user has left. */
  navigationGeneration: RefObject<number>;
  onError(message: string): void;
}) {
  const recipients = composeDrafts.get(composeId).current;
  const target = recipientTargetKey(
    recipients.users,
    recipients.channel || undefined,
  );
  const targetKey = useRef("");
  targetKey.current = target;
  const [preview, setPreview] = useState<{
    key: string;
    channel: string | null | undefined;
  }>({ key: "", channel: undefined });
  const previewGeneration = useRef(0);
  function setChannel(channel: string | null | undefined) {
    setPreview({ key: target, channel });
  }
  async function previewDm(ids: string[]) {
    const navigation = navigationGeneration.current;
    const generation = ++previewGeneration.current;
    const key = recipientTargetKey(ids);
    const isCurrent = () =>
      navigation === navigationGeneration.current &&
      generation === previewGeneration.current &&
      key === targetKey.current;
    try {
      const id = await openDm(ids, true);
      if (isCurrent()) setChannel(id);
    } catch (reason) {
      if (!isCurrent()) return;
      if (
        reason instanceof ApiRejection &&
        reason.message === "channel_not_found"
      )
        setChannel(null);
      else
        onError(
          `Could not preview conversation: ${reason instanceof Error ? reason.message : "Connection interrupted"}.`,
        );
    }
  }
  function cancel() {
    previewGeneration.current++;
  }
  useEffect(() => {
    if (!picking || composeDrafts.loading || composeDrafts.loadError) return;
    const draft = composeDrafts.get(composeId).current;
    setChannel(draft.channel || undefined);
    if (draft.users.length && !draft.channel) void previewDm(draft.users);
    else cancel();
  }, [
    picking,
    composeId,
    target,
    composeDrafts.loading,
    composeDrafts.loadError,
  ]);
  return {
    /** The conversation's id; null when none exists yet; undefined while unknown. */
    channel: preview.key === target ? preview.channel : undefined,
    setChannel,
    /** The recipients right now, for code that finishes later. */
    targetKey,
    cancel,
  };
}

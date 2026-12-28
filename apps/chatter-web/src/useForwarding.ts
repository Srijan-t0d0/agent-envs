import { useLayoutEffect, useRef, useState, type RefObject } from "react";
import {
  ApiRejection,
  forwardMessage,
  loadHistory,
  matchesForwardSchedule,
  scheduleForwardMessage,
  type Channel,
  type ForwardScheduleIntent,
  type ForwardSnapshot,
  type LiveMessage,
  type Message,
  type MessageTarget,
  type ScheduleDate,
  type Workspace,
} from "./api";
import { messageKey } from "./messageKey";
import {
  UnconfirmedMessageTargetRead,
  readForwardTarget,
} from "./messageTarget";
import type { RichBlocks } from "./rich-text";
import type { useScheduled } from "./Scheduling";

const noForwardRows: Message[] = [];

/** One open forward dialog: the message, and where the user was when it opened. */
export type ForwardRequest = {
  snapshot: ForwardSnapshot;
  sourceChannel: string;
  sourceTs: string;
  sourceThreadTs: string | null;
  sourceKind: "im" | "channel";
  sourcePrivate: boolean;
  navigation: number;
  context: number;
  opener: HTMLElement | null;
};

/** Owns the forward dialog, forwards whose outcome is unknown, and broken message links. */
export function useForwarding({
  navigationGeneration,
  appMounted,
  workspace,
  scheduled,
  navigateChannel,
  onNotice,
}: {
  /** Counts navigations: a late answer must not act on a view the user has left. */
  navigationGeneration: RefObject<number>;
  appMounted: RefObject<boolean>;
  workspace: Workspace | undefined;
  scheduled: ReturnType<typeof useScheduled>;
  navigateChannel(channel: Channel, thread?: string, message?: string): void;
  onNotice(notice: string): void;
}) {
  const [forward, setForward] = useState<ForwardRequest>();
  const forwardContext = useRef(0);
  const forwardFocus = useRef<{
    opener: HTMLElement | null;
    navigation: number;
    context: number;
  } | null>(null);
  // Wait for committed modal removal, not an animation frame before it.
  useLayoutEffect(() => {
    if (forward || !forwardFocus.current) return;
    const pending = forwardFocus.current;
    forwardFocus.current = null;
    if (
      pending.navigation === navigationGeneration.current &&
      pending.context === forwardContext.current &&
      document.activeElement === document.body &&
      pending.opener?.isConnected
    )
      pending.opener.focus();
  }, [forward]);
  const [forwardUnknown, setForwardUnknown] = useState<
    Record<
      string,
      {
        destination: string;
        text: string;
        blocks: RichBlocks | null;
        schedule?: ForwardScheduleIntent;
      }
    >
  >({});
  const forwardLocks = useRef(new Set<string>());
  const [forwardRows, setForwardRows] = useState<Record<string, Message[]>>({});
  const [forwardLinkError, setForwardLinkError] = useState<{
    navigation: number;
    context: number;
    opener: HTMLButtonElement | null;
    retry?: MessageTarget;
  }>();
  const forwardLinkRequest = useRef(0);
  const workspaceRef = useRef(workspace);
  workspaceRef.current = workspace;
  function isCurrent(place: { navigation: number; context: number }) {
    return (
      place.navigation === navigationGeneration.current &&
      place.context === forwardContext.current
    );
  }
  function rememberForwardRows(id: string, rows: Message[]) {
    setForwardRows((old) => {
      const existing = old[id] ?? [];
      const seen = new Set(existing.map((item) => item.ts));
      return {
        ...old,
        [id]: [...existing, ...rows.filter((item) => !seen.has(item.ts))],
      };
    });
  }
  /** Opens the message a forward or link came from, or says why it cannot. */
  async function openSource(
    snapshot: MessageTarget,
    opener: HTMLButtonElement,
  ) {
    const navigation = navigationGeneration.current;
    const context = forwardContext.current;
    const request = ++forwardLinkRequest.current;
    let live = false;
    let unconfirmedRead = false;
    try {
      if (
        !workspaceRef.current?.channels.some(
          (item) => item.id === snapshot.channel && item.is_member,
        )
      )
        throw new Error("unavailable");
      await readForwardTarget(
        snapshot.channel,
        snapshot.ts,
        snapshot.thread_ts,
      );
      live = true;
    } catch (reason) {
      unconfirmedRead = reason instanceof UnconfirmedMessageTargetRead;
    }
    if (
      !appMounted.current ||
      navigation !== navigationGeneration.current ||
      context !== forwardContext.current ||
      request !== forwardLinkRequest.current ||
      !opener.isConnected
    )
      return;
    const target = workspaceRef.current?.channels.find(
      (item) => item.id === snapshot.channel && item.is_member,
    );
    if (live && target) {
      navigateChannel(target, snapshot.thread_ts ?? undefined, snapshot.ts);
    } else
      setForwardLinkError({
        navigation,
        context,
        opener,
        ...(unconfirmedRead ? { retry: snapshot } : {}),
      });
  }
  /** Opens the forward dialog for one message. */
  function start(
    channel: Channel,
    message: LiveMessage,
    opener: HTMLElement | null,
  ) {
    const author = workspace?.users.find((user) => user.id === message.user);
    setForward({
      navigation: navigationGeneration.current,
      context: forwardContext.current,
      opener,
      sourceChannel: channel.id,
      sourceTs: message.ts,
      sourceThreadTs:
        message.thread_ts && message.thread_ts !== message.ts
          ? message.thread_ts
          : null,
      sourceKind: channel.is_im ? "im" : "channel",
      sourcePrivate: channel.is_private && !channel.is_im,
      snapshot:
        message.forward_snapshot && !message.text && !message.blocks?.length
          ? message.forward_snapshot
          : {
              channel: channel.id,
              ts: message.ts,
              thread_ts:
                message.thread_ts && message.thread_ts !== message.ts
                  ? message.thread_ts
                  : null,
              user: message.user,
              author_name:
                author?.profile?.display_name ||
                author?.real_name ||
                author?.name ||
                message.user,
              text: message.text,
              blocks: message.blocks ?? null,
              kind: channel.is_im ? "im" : "channel",
              label: channel.is_im ? "Direct Message" : channel.name,
              permalink: "",
              is_private: channel.is_private && !channel.is_im,
              origin_deleted: false,
            },
    });
  }
  /** Closes the dialog and gives focus back to the button that opened it. */
  function close(forward: ForwardRequest) {
    forwardFocus.current = {
      opener: forward.opener,
      navigation: forward.navigation,
      context: forward.context,
    };
    setForward(undefined);
  }
  async function schedule(
    forward: ForwardRequest,
    destination: string,
    text: string,
    blocks: RichBlocks | null,
    when: ScheduleDate,
    id: string,
  ) {
    const key = messageKey(forward.sourceChannel, forward.sourceTs);
    if (forwardLocks.current.has(key) || forwardUnknown[key])
      throw new Error("Check Scheduled before trying again.");
    if (!scheduled.data) throw new ApiRejection("clock_unavailable");
    const intent: ForwardScheduleIntent = {
      source_channel: forward.sourceChannel,
      source_ts: forward.sourceTs,
      source_thread_ts: forward.sourceThreadTs,
      channel: destination,
      text,
      blocks,
      id,
      when: { ...when },
      timezone: scheduled.data.timezone.name,
      expectedProvenance: {
        channel: forward.snapshot.channel,
        ts: forward.snapshot.ts,
        thread_ts: forward.snapshot.thread_ts,
      },
    };
    forwardLocks.current.add(key);
    try {
      await scheduleForwardMessage(intent);
      if (appMounted.current && isCurrent(forward)) {
        close(forward);
        onNotice("Message scheduled.");
      }
      void scheduled.refresh().catch(() => {
        if (appMounted.current)
          onNotice(
            "Message scheduled, but Scheduled could not be refreshed. Check Scheduled before trying again.",
          );
      });
    } catch (reason) {
      if (!(reason instanceof ApiRejection))
        setForwardUnknown((old) => ({
          ...old,
          [key]: { destination, text, blocks, schedule: intent },
        }));
      throw reason;
    } finally {
      forwardLocks.current.delete(key);
    }
  }
  /** Looks for a forward whose outcome is unknown. Returns what to tell the user, if anything. */
  async function check(forward: ForwardRequest, id: string) {
    try {
      const key = messageKey(forward.sourceChannel, forward.sourceTs);
      const uncertain = forwardUnknown[key];
      if (uncertain?.schedule) {
        const data = await scheduled.refresh();
        const item = data.messages.find(
          (row) => row.id === uncertain.schedule?.id,
        );
        if (!item || !matchesForwardSchedule(item, uncertain.schedule))
          return "Scheduled creation is still unconfirmed or changed. Your comment is kept; no retry was made.";
        if (appMounted.current && isCurrent(forward)) {
          setForwardUnknown((old) => {
            const next = { ...old };
            delete next[key];
            return next;
          });
          close(forward);
          onNotice(
            "Forward found in Scheduled. Review its delivery status there.",
          );
        }
        return null;
      }
      const result = await loadHistory(id);
      if (!appMounted.current || !isCurrent(forward)) return null;
      rememberForwardRows(id, result.messages);
      setForward(undefined);
      const target = workspaceRef.current?.channels.find(
        (item) => item.id === id && item.is_member,
      );
      if (target) navigateChannel(target);
      return null;
    } catch {
      return "Could not read destination. Try checking again before forwarding.";
    }
  }
  async function send(
    forward: ForwardRequest,
    destination: string,
    text: string,
    blocks: RichBlocks | null,
  ) {
    const key = messageKey(forward.sourceChannel, forward.sourceTs);
    if (forwardLocks.current.has(key) || forwardUnknown[key])
      return "Check the destination before trying again.";
    forwardLocks.current.add(key);
    let sent = false;
    try {
      const result = await forwardMessage(
        forward.sourceChannel,
        forward.sourceTs,
        destination,
        text,
        blocks,
        forward.snapshot,
      );
      sent = true;
      if (appMounted.current && isCurrent(forward)) {
        rememberForwardRows(result.channel, [result.posted]);
        close(forward);
      }
      return null;
    } catch (reason) {
      if (!sent && reason instanceof ApiRejection)
        return `Forward rejected: ${reason.message}.`;
      setForwardUnknown((old) => ({
        ...old,
        [key]: { destination, text, blocks },
      }));
      return "Forward outcome unknown. Check the destination before trying again.";
    } finally {
      forwardLocks.current.delete(key);
    }
  }
  return {
    /** Counts thread changes; part of "where the user was" with the navigation count. */
    context: forwardContext,
    isCurrent,
    forward,
    unknownOutcome: (forward: ForwardRequest) =>
      forwardUnknown[messageKey(forward.sourceChannel, forward.sourceTs)],
    start,
    close,
    send,
    schedule,
    check,
    linkError: forwardLinkError,
    dismissLinkError: () => setForwardLinkError(undefined),
    linkUnavailable: () =>
      setForwardLinkError({
        navigation: navigationGeneration.current,
        context: forwardContext.current,
        opener: null,
      }),
    openSource,
    rowsFor: (channel: string) => forwardRows[channel] ?? noForwardRows,
    dropRows: (channel: string, rows: Message[]) =>
      setForwardRows((old) =>
        old[channel] === rows ? { ...old, [channel]: noForwardRows } : old,
      ),
  };
}

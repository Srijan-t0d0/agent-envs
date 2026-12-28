import { useEffect, useRef, useState } from "react";
import {
  loadUpdates,
  markConversation,
  markThread,
  tsBefore,
  type Channel,
  type Message,
  type ReadState,
  type Workspace,
} from "./api";

/** Owns unread counts and the unread divider, kept fresh by polling the server. */
export function useReadState({
  refreshWorkspace,
  onConversationChanged,
  onActivityChanged,
}: {
  refreshWorkspace(signal: AbortSignal): Promise<Workspace>;
  /** Another client changed the open conversation. */
  onConversationChanged(channel: string): void;
  onActivityChanged(): void;
}) {
  const [unreads, setUnreads] = useState<Record<string, ReadState>>({});
  const [activityUnread, setActivityUnread] = useState(0);
  const [unreadBoundary, setUnreadBoundary] = useState<{
    channel: string;
    lastRead: string;
  } | null>(null);
  const manualUnread = useRef<string | null>(null);
  const signatures = useRef<Record<string, string>>({});
  const openedKey = useRef("");
  const lastActivityUnread = useRef(-1);
  const pollState = useRef({ running: false, again: false });
  const liveView = useRef({
    selected: null as string | null,
    open: false,
    thread: undefined as string | undefined,
    epoch: 0,
    workspace: undefined as Workspace | undefined,
  });
  /** Tells the next poll what is on screen; call it while rendering. */
  function showing(view: typeof liveView.current) {
    liveView.current = view;
  }
  async function poll() {
    if (pollState.current.running) {
      pollState.current.again = true;
      return;
    }
    pollState.current.running = true;
    try {
      const { channels, activityUnread: unreadActivity } = await loadUpdates();
      const view = liveView.current;
      const members =
        view.workspace?.channels
          .filter((item) => item.is_member)
          .map((item) => item.id) ?? [];
      if (
        view.workspace &&
        (members.length !== Object.keys(channels).length ||
          members.some((id) => !channels[id]))
      )
        void refreshWorkspace(new AbortController().signal).catch(() => {});
      const id = view.selected;
      const state = id ? channels[id] : undefined;
      if (id && state && view.open) {
        const key = `${id}:${view.epoch}`;
        if (openedKey.current !== key) {
          // Capture the boundary before marking read so the divider can show it.
          openedKey.current = key;
          manualUnread.current = null;
          setUnreadBoundary(
            state.unread_count
              ? { channel: id, lastRead: state.last_read }
              : null,
          );
          if (view.thread) void markThread(id, view.thread).catch(() => {});
        } else if (
          signatures.current[id] !== undefined &&
          signatures.current[id] !== state.signature
        ) {
          onConversationChanged(id);
          if (view.thread) void markThread(id, view.thread).catch(() => {});
        }
        if (
          state.unread_count > 0 &&
          manualUnread.current !== id &&
          document.visibilityState === "visible"
        ) {
          await markConversation(id, state.latest);
          channels[id] = {
            ...state,
            last_read: state.latest,
            unread_count: 0,
            mention_count: 0,
            at_mention_count: 0,
          };
        }
      }
      signatures.current = Object.fromEntries(
        Object.entries(channels).map(([key, value]) => [key, value.signature]),
      );
      setUnreads(channels);
      if (lastActivityUnread.current !== unreadActivity) {
        lastActivityUnread.current = unreadActivity;
        onActivityChanged();
      }
      setActivityUnread(unreadActivity);
    } catch {
      // Polling is best effort; the next tick retries.
    } finally {
      pollState.current.running = false;
      if (pollState.current.again) {
        pollState.current.again = false;
        void poll();
      }
    }
  }
  useEffect(() => {
    const timer = window.setInterval(() => void poll(), 3000);
    return () => window.clearInterval(timer);
  }, []);
  async function markUnread(channelId: string, message: Message) {
    const boundary = tsBefore(message.ts);
    manualUnread.current = channelId;
    setUnreadBoundary({ channel: channelId, lastRead: boundary });
    try {
      await markConversation(channelId, boundary);
    } finally {
      void poll();
    }
  }
  async function markRead(channelId: string) {
    const latest = unreads[channelId]?.latest;
    manualUnread.current = null;
    setUnreadBoundary(null);
    if (latest) {
      try {
        await markConversation(channelId, latest);
      } finally {
        void poll();
      }
    }
  }
  function markAllRead(channels: Channel[]) {
    const targets = channels.filter(
      (c) =>
        c.is_member && unreads[c.id]?.unread_count && unreads[c.id]?.latest,
    );
    void Promise.all(
      targets.map((c) =>
        markConversation(c.id, unreads[c.id]!.latest).catch(() => {}),
      ),
    ).then(() => poll());
  }
  return {
    unreads,
    boundary: unreadBoundary,
    activityUnread,
    showing,
    poll,
    markRead,
    markUnread,
    markAllRead,
  };
}

import { useEffect, useRef, useState, type MouseEvent } from "react";
import {
  ApiRejection,
  loadWorkspace,
  loadReplies,
  mutateReaction,
  postMessage,
  type Channel,
  type Message,
  type Reaction,
  type Workspace,
} from "./api";
import { ChannelView } from "./ChannelView";
import type { ReactionControls } from "./Reactions";
import { Icon, Unavailable } from "./icons";

function selectedFromUrl(): string | null {
  return new URLSearchParams(window.location.search).get("channel");
}
type ComposeState = {
  draft: string;
  pending: boolean;
  error: string;
  confirmed: Message[];
};
const emptyComposer: ComposeState = {
  draft: "",
  pending: false,
  error: "",
  confirmed: [],
};

export function App() {
  const [workspace, setWorkspace] = useState<Workspace>();
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [selected, setSelected] = useState(selectedFromUrl);
  const [composers, setComposers] = useState<Record<string, ComposeState>>({});
  const pending = useRef(new Set<string>());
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
  const reactionKey = (channel: string, ts: string) =>
    JSON.stringify([channel, ts]);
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
  function observeReactions(
    channel: string,
    messages: Message[],
    started: number,
  ) {
    setReactionState((previous) => {
      const next = { ...previous };
      for (const message of messages) {
        const key = reactionKey(channel, message.ts);
        const state = previous[key];
        if (
          state &&
          !state.pending &&
          !state.recover &&
          (reactionVersions.current[key] ?? 0) <= started
        )
          next[key] = { ...state, reactions: message.reactions ?? [] };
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
        reactionVersions.current[reactionKey(channel, ts)] =
          ++reactionEpoch.current;
        patchReaction(reactionKey(channel, ts), {
          reactions: target.reactions ?? [],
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
    const key = reactionKey(channel, ts);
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
    const key = reactionKey(channel, ts);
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
  function reactionControls(
    channel: Channel,
    message: Message,
  ): ReactionControls {
    const state = reactionState[reactionKey(channel.id, message.ts)];
    return {
      reactions: state?.reactions ?? message.reactions ?? [],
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
  const [threadParents, setThreadParents] = useState<Record<string, Message>>(
    {},
  );
  function rememberParent(channel: string, parent: Message) {
    const key = JSON.stringify([channel, parent.ts]);
    setThreadParents((previous) => {
      if ((previous[key]?.reply_count ?? 0) > (parent.reply_count ?? 0))
        return previous;
      return { ...previous, [key]: parent };
    });
  }

  useEffect(() => {
    const onPop = () => setSelected(selectedFromUrl());
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    setError("");
    loadWorkspace(controller.signal)
      .then((value) => {
        if (!active) return;
        setWorkspace(value);
        if (selectedFromUrl() === null) {
          const channel =
            value.channels.find((c) => c.name === "general") ??
            value.channels[0];
          if (channel) {
            const url = new URL(window.location.href);
            url.searchParams.set("channel", channel.id);
            window.history.replaceState(null, "", url);
            setSelected(channel.id);
          }
        }
      })
      .catch((reason: unknown) => {
        if (active)
          setError(
            reason instanceof Error ? reason.message : "Workspace unavailable.",
          );
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [attempt]);

  function navigate(event: MouseEvent<HTMLAnchorElement>, channel: Channel) {
    if (
      event.metaKey ||
      event.ctrlKey ||
      event.shiftKey ||
      event.altKey ||
      event.button !== 0
    )
      return;
    event.preventDefault();
    const url = new URL(window.location.href);
    url.searchParams.set("channel", channel.id);
    window.history.pushState(null, "", url);
    setSelected(channel.id);
  }
  function updateComposer(channel: string, patch: Partial<ComposeState>) {
    setComposers((previous) => ({
      ...previous,
      [channel]: { ...(previous[channel] ?? emptyComposer), ...patch },
    }));
  }
  async function send(channel: string, threadTs?: string) {
    const key = threadTs ? JSON.stringify([channel, threadTs]) : channel;
    const state = composers[key] ?? emptyComposer;
    if (!state.draft.trim() || pending.current.has(key)) return;
    pending.current.add(key);
    updateComposer(key, { pending: true, error: "" });
    try {
      const posted = await postMessage(channel, state.draft, threadTs);
      if (threadTs)
        void loadReplies(channel, threadTs)
          .then((page) => {
            const parent = page.messages.find(
              (message) => message.ts === threadTs,
            );
            if (parent) rememberParent(channel, parent);
          })
          .catch(() => {});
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
      updateComposer(key, {
        pending: false,
        error: `Send not confirmed: ${detail}. Your draft is kept. ${threadTs ? "Reload or reopen this thread and check its replies" : "Check channel history"} before trying again; the message may already have been saved.`,
      });
    } finally {
      pending.current.delete(key);
    }
  }

  const channel = workspace?.channels.find((c) => c.id === selected);
  const currentUser = workspace?.users.find((u) => u.id === workspace.userId);
  const composer = channel
    ? (composers[channel.id] ?? emptyComposer)
    : emptyComposer;
  return (
    <div className="workspace-shell">
      <a className="skip-link" href="#channel-main">
        Skip to channel
      </a>
      <header className="topbar">
        <div className="history-tools" aria-label="History controls">
          <Unavailable name="Back in history">
            <Icon name="back" />
          </Unavailable>
          <Unavailable name="Forward in history">
            <Icon name="forward" />
          </Unavailable>
          <Unavailable name="History">
            <Icon name="clock" />
          </Unavailable>
        </div>
        <button
          className="search-control"
          disabled
          title="Search is not available in this slice"
        >
          <Icon name="search" />
          <span>Search {workspace?.team ?? "Chatter"}</span>
        </button>
        <Unavailable name="Help">
          <Icon name="help" />
        </Unavailable>
      </header>
      <nav className="app-rail" aria-label="Workspace applications">
        <div className="workspace-badge" aria-label="Chatter workspace">
          C
        </div>
        <div className="rail-active">
          <Icon name="home" />
          <span>Home</span>
        </div>
        {(["DMs", "Activity", "Files", "Agents & tools"] as const).map(
          (name, i) => (
            <Unavailable key={name} name={name} className="rail-item">
              <Icon name={(["chat", "bell", "files", "apps"] as const)[i]} />
              <span>{name}</span>
            </Unavailable>
          ),
        )}
        <div className="rail-bottom">
          <Unavailable name="Settings">
            <Icon name="settings" />
          </Unavailable>
          <div
            className="self-avatar"
            title={currentUser?.real_name ?? "Test user"}
          >
            {currentUser?.real_name
              .split(" ")
              .map((s) => s[0])
              .join("") ?? "…"}
          </div>
        </div>
      </nav>
      <aside className="sidebar" aria-label="Channel sidebar">
        <header className="sidebar-header">
          <strong>{workspace?.team ?? "Chatter"}</strong>
          <Unavailable name="Workspace actions">
            <Icon name="chevron" />
          </Unavailable>
          <Unavailable name="New message">
            <Icon name="compose" />
          </Unavailable>
        </header>
        <div className="sidebar-content">
          <button
            className="find-conversation"
            disabled
            title="Conversation search is not available"
          >
            <Icon name="search" />
            Find a conversation…
          </button>
          <div className="sidebar-shortcuts">
            <Unavailable name="Huddles">
              <Icon name="headphones" />
              Huddles
            </Unavailable>
            <Unavailable name="Directories">
              <Icon name="directory" />
              Directories
            </Unavailable>
          </div>
          <div className="sidebar-section-label">
            <Icon name="star" />
            Starred
          </div>
          <p className="starred-empty">
            Starred conversations are not available.
          </p>
          <nav className="channel-list" aria-label="Channels">
            <h2>
              <Icon name="chevron" />
              Channels
            </h2>
            {!workspace && !error ? (
              <p role="status">Loading channels…</p>
            ) : null}
            {workspace?.channels.map((item) => (
              <a
                key={item.id}
                href={`?channel=${encodeURIComponent(item.id)}`}
                aria-label={`#${item.name}`}
                aria-current={selected === item.id ? "page" : undefined}
                onClick={(event) => navigate(event, item)}
              >
                <Icon name={item.is_private ? "lock" : "hash"} />
                <span>{item.name}</span>
                {!item.is_member ? <small>Not joined</small> : null}
              </a>
            ))}
            {workspace && !workspace.channels.length ? (
              <p>No visible channels.</p>
            ) : null}
          </nav>
          <Unavailable name="Add channels" className="sidebar-add">
            <Icon name="plus" />
            Add channels
          </Unavailable>
          <div className="sidebar-section-label">
            <Icon name="chevron" />
            Direct messages
          </div>
          <p className="sidebar-exclusion">
            Direct messages and apps are not available.
          </p>
        </div>
        <div className="scope-note">Local test workspace · Limited slice</div>
      </aside>
      <main id="channel-main" className="channel-main">
        {error ? (
          <div className="state-panel">
            <h1>Workspace unavailable</h1>
            <p role="alert">{error}</p>
            <button onClick={() => setAttempt((n) => n + 1)}>
              Try loading again
            </button>
          </div>
        ) : !workspace ? (
          <div className="state-panel" role="status">
            Loading workspace…
          </div>
        ) : channel ? (
          <ChannelView
            key={channel.id}
            channel={channel}
            users={workspace.users}
            reactionControls={(message) => reactionControls(channel, message)}
            reactionReadEpoch={() => reactionEpoch.current}
            onReactionRead={(messages, epoch) =>
              observeReactions(channel.id, messages, epoch)
            }
            composer={composer}
            onDraft={(draft) => updateComposer(channel.id, { draft })}
            onSend={() => void send(channel.id)}
            threadParent={(ts) =>
              threadParents[JSON.stringify([channel.id, ts])]
            }
            onThreadParent={(parent) => rememberParent(channel.id, parent)}
            threadComposer={(ts) =>
              composers[JSON.stringify([channel.id, ts])] ?? emptyComposer
            }
            onThreadDraft={(ts, draft) =>
              updateComposer(JSON.stringify([channel.id, ts]), { draft })
            }
            onThreadSend={(ts) => void send(channel.id, ts)}
          />
        ) : (
          <div className="state-panel">
            <h1>Channel unavailable</h1>
            <p role="alert">
              This channel does not exist or is not accessible. Choose a channel
              from the sidebar.
            </p>
          </div>
        )}
      </main>
    </div>
  );
}

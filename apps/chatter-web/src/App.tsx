import { useEffect, useRef, useState, type MouseEvent } from "react";
import "./channel-management.css";
import {
  ApiRejection,
  loadWorkspace,
  manageChannel,
  replacePrivateChannel,
  loadReplies,
  mutateReaction,
  updateMessage,
  deleteMessage,
  openDm,
  openDmResult,
  setGroupName as saveGroupName,
  postMessage,
  postNamedGroup,
  type Channel,
  type Message,
  type Reaction,
  type Workspace,
} from "./api";
import { ChannelView } from "./ChannelView";
import type { MessageMutation } from "./MessageEditor";
import { People } from "./People";
import { Details } from "./Details";
import { CreateChannel } from "./CreateChannel";
import { RecipientPicker } from "./RecipientPicker";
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
  const [picking, setPicking] = useState(false);
  const [channelDirectory, setChannelDirectory] = useState(false);
  const [createChannel, setCreateChannel] = useState(false);
  const createChannelButton = useRef<HTMLButtonElement>(null);
  const [channelName, setChannelName] = useState("");
  const [privateChannel, setPrivateChannel] = useState(false);
  const [channelSearch, setChannelSearch] = useState("");
  const [showArchived, setShowArchived] = useState(false);
  const [managementError, setManagementError] = useState("");
  const [managementPending, setManagementPending] = useState(false);
  const [managementUnknown, setManagementUnknown] = useState(false);
  const [directory, setDirectory] = useState(
    () => new URLSearchParams(window.location.search).get("view") === "people",
  );
  const [details, setDetails] = useState<"about" | "members">();
  const [recipients, setRecipients] = useState<string[]>([]);
  const [groupName, setGroupName] = useState("");
  const [pickerTarget, setPickerTarget] = useState<string>();
  const recipientKey = useRef("");
  recipientKey.current = pickerTarget
    ? `channel:${pickerTarget}`
    : JSON.stringify([...recipients].sort());
  const [pickerChannel, setPickerChannel] = useState<string | null>();
  const [pickerVersion, setPickerVersion] = useState(0);
  const [dmError, setDmError] = useState("");
  const [dmPending, setDmPending] = useState(false);
  const [dmUnknown, setDmUnknown] = useState(false);
  const managementLock = useRef(false);
  const navigationGeneration = useRef(0);
  const previewGeneration = useRef(0);
  const workspaceGeneration = useRef(0);
  async function refreshWorkspace(signal: AbortSignal) {
    const generation = ++workspaceGeneration.current;
    const value = await loadWorkspace(signal);
    if (generation === workspaceGeneration.current) setWorkspace(value);
    return value;
  }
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
        reactionVersions.current[reactionKey(channel, ts)] =
          ++reactionEpoch.current;
        patchReaction(reactionKey(channel, ts), {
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
  const [messagePatches, setMessagePatches] = useState<
    Record<string, Message | null>
  >({});
  const [messageMutations, setMessageMutations] = useState<
    Record<string, MessageMutation>
  >({});
  const [messageEpoch, setMessageEpoch] = useState(0);
  const [metadataEpoch, setMetadataEpoch] = useState<Record<string, number>>(
    {},
  );
  function refreshMetadataHistory(id: string) {
    setMetadataEpoch((current) => ({
      ...current,
      [id]: (current[id] ?? 0) + 1,
    }));
  }
  const messageLocks = useRef(new Set<string>());
  const messageVersion = useRef(0);
  function resolveMessage(channel: string, message: Message): Message | null {
    const key = reactionKey(channel, message.ts);
    if (!Object.hasOwn(messagePatches, key)) return message;
    const patch = messagePatches[key];
    if (!patch) return null;
    if (patch.deleted) {
      const count = threadParents[key]?.reply_count ?? patch.reply_count;
      return count ? { ...patch, reply_count: count } : null;
    }
    return message.deleted
      ? patch
      : { ...message, text: patch.text, edited: patch.edited };
  }
  async function changeMessage(
    channel: string,
    message: Message,
    text?: string,
  ): Promise<boolean> {
    if (message.deleted) return false;
    const key = reactionKey(channel, message.ts);
    if (messageLocks.current.has(key) || messageMutations[key]?.unknown)
      return false;
    messageLocks.current.add(key);
    messageVersion.current++;
    setMessageMutations((old) => ({ ...old, [key]: { pending: true } }));
    try {
      const updated =
        text === undefined
          ? (await deleteMessage(channel, message.ts), null)
          : await updateMessage(channel, message.ts, text);
      setMessagePatches((old) => ({
        ...old,
        [key]: updated
          ? { ...message, ...updated }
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
        const parentKey = reactionKey(channel, message.thread_ts);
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
  const [threadParents, setThreadParents] = useState<Record<string, Message>>(
    {},
  );
  function rememberParent(channel: string, parent: Message) {
    const key = JSON.stringify([channel, parent.ts]);
    setThreadParents((previous) => {
      return { ...previous, [key]: parent };
    });
  }

  useEffect(() => {
    const onPop = () => {
      navigationGeneration.current++;
      setChannelDirectory(false);
      setSelected(selectedFromUrl());
      setDirectory(
        new URLSearchParams(window.location.search).get("view") === "people",
      );
      setPicking(false);
    };
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    setError("");
    const navigation = navigationGeneration.current;
    refreshWorkspace(controller.signal)
      .then((value) => {
        if (!active || navigation !== navigationGeneration.current) return;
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
    navigateChannel(channel);
  }
  function navigateChannel(channel: Channel) {
    navigationGeneration.current++;
    setPicking(false);
    setDirectory(false);
    setChannelDirectory(false);
    setDetails(undefined);
    const url = new URL(window.location.href);
    url.searchParams.set("channel", channel.id);
    url.searchParams.delete("view");
    window.history.pushState(null, "", url);
    setSelected(channel.id);
  }
  function updateComposer(channel: string, patch: Partial<ComposeState>) {
    setComposers((previous) => ({
      ...previous,
      [channel]: { ...(previous[channel] ?? emptyComposer), ...patch },
    }));
  }
  async function send(channel: string, threadTs?: string, picker = false) {
    const key = picker
      ? "picker"
      : threadTs
        ? JSON.stringify([channel, threadTs])
        : channel;
    const state = composers[key] ?? emptyComposer;
    if (!state.draft.trim() || pending.current.has(key)) return;
    pending.current.add(key);
    updateComposer(key, { pending: true, error: "" });
    try {
      const posted = await postMessage(channel, state.draft, threadTs);
      if (threadTs) {
        const version = messageVersion.current;
        void loadReplies(channel, threadTs)
          .then((page) => {
            if (version !== messageVersion.current) return;
            const parent = page.messages.find(
              (message) => message.ts === threadTs,
            );
            if (parent) rememberParent(channel, parent);
          })
          .catch(() => {});
      }
      setComposers((previous) => {
        const current = previous[key] ?? emptyComposer;
        return {
          ...previous,
          [key]: {
            ...current,
            pending: false,
            error: "",
            draft: current.draft === state.draft ? "" : current.draft,
            confirmed: picker
              ? current.confirmed
              : [
                  ...current.confirmed.filter((m) => m.ts !== posted.ts),
                  posted,
                ],
          },
          ...(picker
            ? {
                [channel]: {
                  ...(previous[channel] ?? emptyComposer),
                  confirmed: [
                    ...(previous[channel]?.confirmed ?? []).filter(
                      (m) => m.ts !== posted.ts,
                    ),
                    posted,
                  ],
                },
              }
            : {}),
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

  async function previewDm(ids: string[]) {
    const navigation = navigationGeneration.current;
    const preview = ++previewGeneration.current;
    const key = JSON.stringify([...ids].sort());
    try {
      const id = await openDm(ids, true);
      if (
        navigation === navigationGeneration.current &&
        preview === previewGeneration.current &&
        key === recipientKey.current
      )
        setPickerChannel(id);
    } catch (reason) {
      if (
        navigation !== navigationGeneration.current ||
        preview !== previewGeneration.current ||
        key !== recipientKey.current
      )
        return;
      if (
        reason instanceof ApiRejection &&
        reason.message === "channel_not_found"
      )
        setPickerChannel(null);
      else
        setDmError(
          `Could not preview conversation: ${reason instanceof Error ? reason.message : "Connection interrupted"}.`,
        );
    }
  }
  async function sendPicker() {
    const state = composers.picker ?? emptyComposer;
    if (
      (!recipients.length && !pickerTarget) ||
      !state.draft.trim() ||
      pending.current.has("picker") ||
      dmUnknown
    )
      return;
    const ids = [...recipients];
    const key = pickerTarget
      ? `channel:${pickerTarget}`
      : JSON.stringify([...ids].sort());
    const navigation = navigationGeneration.current;
    pending.current.add("picker");
    setDmPending(true);
    setDmError("");
    updateComposer("picker", { pending: true, error: "" });
    let stage: "open" | "post" | "refresh" = "open";
    try {
      const opened = pickerTarget
        ? { id: pickerTarget, created: false }
        : await openDmResult(ids);
      const id = opened.id;
      const observed = workspace!.channels.find(
        (item) => item.id === pickerChannel,
      );
      const naming =
        Boolean(groupName.trim()) &&
        (pickerChannel === null ||
          (observed?.is_mpim &&
            observed.id === id &&
            !observed.group_display_name));
      if (
        groupName.trim() &&
        pickerChannel !== null &&
        (!observed || observed.id !== id)
      )
        throw new ApiRejection("conversation_changed");
      stage = "post";
      const posted = naming
        ? await postNamedGroup(id, state.draft, groupName)
        : await postMessage(id, state.draft);
      if (naming) refreshMetadataHistory(id);
      setComposers((previous) => {
        const current = previous.picker ?? emptyComposer;
        return {
          ...previous,
          picker: {
            ...current,
            pending: false,
            draft:
              navigation === navigationGeneration.current &&
              key === recipientKey.current &&
              current.draft === state.draft
                ? ""
                : current.draft,
          },
          [id]: {
            ...(previous[id] ?? emptyComposer),
            confirmed: [
              ...(previous[id]?.confirmed ?? []).filter(
                (m) => m.ts !== posted.ts,
              ),
              posted,
            ],
          },
        };
      });
      stage = "refresh";
      await refreshWorkspace(new AbortController().signal);
      if (
        navigation !== navigationGeneration.current ||
        key !== recipientKey.current
      )
        return;
      previewGeneration.current++;
      const url = new URL(window.location.href);
      url.searchParams.set("channel", id);
      url.searchParams.delete("view");
      window.history.pushState(null, "", url);
      setSelected(id);
      setPickerChannel(id);
      setPicking(false);
    } catch (reason) {
      if (stage !== "refresh" && reason instanceof ApiRejection) {
        if (
          navigation === navigationGeneration.current &&
          key === recipientKey.current
        )
          if (stage === "post") setDmUnknown(true);
        setDmError(
          stage === "post"
            ? `Send rejected: ${reason.message}. The message was not sent. Reload before trying again.`
            : `Action rejected: ${reason.message}.`,
        );
      } else {
        setDmUnknown(true);
        setDmError(
          stage === "open"
            ? "Conversation outcome unknown. Reload before trying again; it may have been opened."
            : stage === "post"
              ? "Send outcome unknown. Reload and check history before trying again; the message and name may have been saved."
              : "Message sent, but refresh failed. Reload to see the current state.",
        );
      }
      updateComposer("picker", { pending: false });
    } finally {
      pending.current.delete("picker");
      setDmPending(false);
    }
  }
  async function manage(
    method: string,
    args: Record<string, unknown>,
  ): Promise<boolean> {
    if (managementLock.current || managementPending || managementUnknown)
      return false;
    managementLock.current = true;
    const navigation = navigationGeneration.current;
    setManagementPending(true);
    setManagementError("");
    let confirmed = false;
    try {
      const id =
        method === "replacePrivate"
          ? await replacePrivateChannel(
              args.channel as string,
              args.users as string[],
            )
          : method === "groupName"
            ? (await saveGroupName(
                args.channel as string,
                args.name as string,
                false,
                args.expected_name as string,
              ),
              undefined)
            : await manageChannel(method, args);
      confirmed = true;
      if (
        ["groupName", "rename", "setTopic", "setPurpose"].includes(method) &&
        typeof args.channel === "string"
      )
        refreshMetadataHistory(args.channel);
      const updated = await refreshWorkspace(new AbortController().signal);
      if (
        (method === "create" || method === "replacePrivate") &&
        id &&
        navigation === navigationGeneration.current
      ) {
        const url = new URL(window.location.href);
        url.searchParams.set("channel", id);
        url.searchParams.delete("view");
        window.history.pushState(null, "", url);
        setSelected(id);
        setChannelDirectory(false);
        setDetails(undefined);
        setCreateChannel(false);
        setChannelName((current) => (current === args.name ? "" : current));
      }
      if (
        method === "leave" &&
        navigation === navigationGeneration.current &&
        !updated.channels.some((c) => c.id === args.channel)
      )
        setDetails(undefined);
      return true;
    } catch (reason) {
      if (!confirmed && reason instanceof ApiRejection)
        setManagementError(`Action rejected: ${reason.message}.`);
      else {
        setManagementUnknown(true);
        setManagementError(
          confirmed
            ? "Saved, but refresh failed. Reload to see the current state."
            : "Action outcome unknown. Reload before trying again; it may have been saved.",
        );
      }
      return false;
    } finally {
      managementLock.current = false;
      setManagementPending(false);
    }
  }
  function messagePerson(id: string) {
    navigationGeneration.current++;
    setDetails(undefined);
    setDirectory(false);
    recipientKey.current = JSON.stringify([id]);
    setRecipients([id]);
    setGroupName("");
    setPickerTarget(undefined);
    setPickerVersion((version) => version + 1);
    setPickerChannel(undefined);
    setPicking(true);
    void previewDm([id]);
  }
  function existingDm(id: string) {
    if (!workspace) return [];
    return workspace.channels
      .filter(
        (item) =>
          (item.is_im || item.is_mpim) &&
          item.is_member &&
          !item.is_archived &&
          item.members?.includes(workspace.userId) &&
          item.members.includes(id) &&
          (item.is_mpim ||
            item.members.length === (id === workspace.userId ? 1 : 2)),
      )
      .map((channel) => ({
        id: channel.id,
        label: dmName(channel),
        participantCount: channel.members!.filter(
          (member) => member !== workspace.userId,
        ).length,
        open: () => navigateChannel(channel),
      }));
  }
  function dmName(item: Channel): string {
    if (item.is_mpim && item.group_display_name) return item.group_display_name;
    const ids = item.members?.filter((id) => id !== workspace?.userId) ?? [];
    if (!ids.length && item.members?.includes(workspace?.userId ?? ""))
      ids.push(workspace!.userId);
    return ids
      .map((id) => workspace?.users.find((u) => u.id === id)?.real_name ?? id)
      .join(", ");
  }
  const selectedChannel = workspace?.channels.find(
    (c) => c.id === (picking ? pickerChannel : selected),
  );
  const prospectiveChannel: Channel | undefined =
    picking && recipients.length > 0 && pickerChannel == null && workspace
      ? {
          id: "",
          name: "",
          is_private: true,
          is_archived: false,
          is_member: true,
          num_members: new Set([...recipients, workspace.userId]).size,
          is_im: new Set([...recipients, workspace.userId]).size <= 2,
          is_mpim: new Set([...recipients, workspace.userId]).size > 2,
          members: [...new Set([...recipients, workspace.userId])],
        }
      : undefined;
  const activeChannel = selectedChannel ?? prospectiveChannel;
  const channel =
    activeChannel && (activeChannel.is_im || activeChannel.is_mpim)
      ? { ...activeChannel, name: dmName(activeChannel) }
      : activeChannel;
  const currentUser = workspace?.users.find((u) => u.id === workspace.userId);
  const composer = picking
    ? {
        ...(composers["picker"] ?? emptyComposer),
        confirmed: channel ? (composers[channel.id]?.confirmed ?? []) : [],
      }
    : channel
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
          <button
            aria-label="New message"
            onClick={() => {
              navigationGeneration.current++;
              setChannelDirectory(false);
              setDirectory(false);
              setRecipients([]);
              setGroupName("");
              setPickerTarget(undefined);
              setPickerVersion((version) => version + 1);
              setPickerChannel(undefined);
              setPicking(true);
            }}
          >
            <Icon name="compose" />
          </button>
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
            <button
              onClick={() => {
                navigationGeneration.current++;
                setChannelDirectory(false);
                setDirectory(true);
                setPicking(false);
                const url = new URL(window.location.href);
                url.searchParams.set("view", "people");
                window.history.pushState(null, "", url);
              }}
            >
              <Icon name="directory" />
              Directories
            </button>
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
            {workspace?.channels
              .filter(
                (item) => !item.is_im && !item.is_mpim && !item.is_archived,
              )
              .map((item) => (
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
          <button
            className="sidebar-add"
            onClick={() => {
              navigationGeneration.current++;
              setChannelDirectory(true);
              setDirectory(false);
              setPicking(false);
              setDetails(undefined);
            }}
          >
            <Icon name="plus" />
            Add channels
          </button>
          <div className="sidebar-section-label">
            <Icon name="chevron" />
            Direct messages
          </div>
          <nav className="channel-list" aria-label="Direct messages">
            {workspace?.channels
              .filter((item) => item.is_im || item.is_mpim)
              .map((item) => (
                <a
                  key={item.id}
                  href={`?channel=${encodeURIComponent(item.id)}`}
                  aria-current={selected === item.id ? "page" : undefined}
                  onClick={(event) => {
                    setPicking(false);
                    navigate(event, item);
                  }}
                >
                  <Icon name="chat" />
                  <span>{dmName(item)}</span>
                </a>
              ))}
            <button
              onClick={() => {
                navigationGeneration.current++;
                setChannelDirectory(false);
                setDirectory(false);
                setRecipients([]);
                setGroupName("");
                setPickerTarget(undefined);
                setPickerVersion((version) => version + 1);
                setPickerChannel(undefined);
                setPicking(true);
              }}
            >
              New direct message
            </button>
          </nav>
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
        ) : channelDirectory ? (
          <div className="people-view">
            <header>
              <h1>Channels</h1>
              <span className="people-tab">Channels</span>
            </header>
            <div className="people-search">
              <label>
                Search channels
                <input
                  type="search"
                  value={channelSearch}
                  onChange={(e) => setChannelSearch(e.target.value)}
                />
              </label>
              <label>
                <input
                  type="checkbox"
                  checked={showArchived}
                  onChange={(e) => setShowArchived(e.target.checked)}
                />{" "}
                Show archived channels
              </label>
              <button
                ref={createChannelButton}
                onClick={() => {
                  navigationGeneration.current++;
                  setChannelName("");
                  setPrivateChannel(false);
                  if (!managementUnknown) setManagementError("");
                  setCreateChannel(true);
                }}
              >
                Create channel
              </button>
            </div>
            {createChannel ? (
              <CreateChannel
                team={workspace.team}
                name={channelName}
                onName={setChannelName}
                isPrivate={privateChannel}
                onPrivacy={setPrivateChannel}
                pending={managementPending}
                unknown={managementUnknown}
                error={managementError}
                onClose={() => {
                  navigationGeneration.current++;
                  setCreateChannel(false);
                  createChannelButton.current?.focus();
                }}
                onCreate={() =>
                  void manage("create", {
                    name: channelName,
                    is_private: privateChannel,
                  })
                }
              />
            ) : null}
            <nav className="channel-directory" aria-label="Browse channels">
              {workspace.channels
                .filter(
                  (c) =>
                    !c.is_im &&
                    !c.is_mpim &&
                    c.is_archived === showArchived &&
                    c.name.toLowerCase().includes(channelSearch.toLowerCase()),
                )
                .map((c) => (
                  <a
                    key={c.id}
                    href={`?channel=${encodeURIComponent(c.id)}`}
                    onClick={(e) => {
                      setChannelDirectory(false);
                      navigate(e, c);
                    }}
                  >
                    # {c.name}
                    <small>
                      {c.num_members} members {c.is_member ? "· Joined" : ""}
                      {c.is_archived ? " · Archived" : ""}
                    </small>
                  </a>
                ))}
            </nav>
          </div>
        ) : directory ? (
          <People
            currentUserId={workspace.userId}
            worldTime={workspace.worldTime}
            onMessage={messagePerson}
            existingDm={existingDm}
          />
        ) : (
          <>
            {picking ? (
              <>
                <header className="new-message-header">
                  <h1>New message</h1>
                </header>
                <RecipientPicker
                  key={pickerVersion}
                  users={workspace.users}
                  channels={workspace.channels}
                  recentChannels={workspace.recentChannels}
                  currentUserId={workspace.userId}
                  recipients={recipients}
                  target={pickerTarget}
                  busy={dmPending || dmUnknown}
                  groupName={groupName}
                  onGroupName={setGroupName}
                  canName={
                    pickerChannel === null ||
                    Boolean(
                      selectedChannel?.is_mpim &&
                      !selectedChannel.group_display_name,
                    )
                  }
                  onChange={(ids, target) => {
                    navigationGeneration.current++;
                    const nextKey = target
                      ? `channel:${target}`
                      : JSON.stringify([...ids].sort());
                    if (nextKey !== recipientKey.current) setGroupName("");
                    recipientKey.current = nextKey;
                    setRecipients(ids);
                    setPickerTarget(target);
                    setPickerChannel(target);
                    setDmError("");
                    if (ids.length) void previewDm(ids);
                  }}
                />
                {dmPending ? <p role="status">Opening conversation…</p> : null}
                {dmError && !dmUnknown ? <p role="alert">{dmError}</p> : null}
              </>
            ) : null}
            {channel ? (
              <ChannelView
                key={channel.id}
                embedded={picking}
                prospective={picking && pickerChannel == null}
                channel={channel}
                users={workspace.users}
                currentUserId={workspace.userId}
                worldTime={workspace.worldTime}
                resolveMessage={(message) =>
                  resolveMessage(channel.id, message)
                }
                messageMutation={(ts) =>
                  messageMutations[reactionKey(channel.id, ts)]
                }
                onChangeMessage={(message, text) =>
                  changeMessage(channel.id, message, text)
                }
                messageEpoch={messageEpoch}
                metadataEpoch={metadataEpoch[channel.id] ?? 0}
                onMessagePerson={messagePerson}
                existingDm={existingDm}
                onDetails={(members) => {
                  navigationGeneration.current++;
                  setDetails(members ? "members" : "about");
                }}
                reactionControls={(message) =>
                  reactionControls(channel, message)
                }
                reactionReadEpoch={() => reactionEpoch.current}
                onReactionRead={(messages, epoch) =>
                  observeReactions(channel.id, messages, epoch)
                }
                composer={composer}
                onDraft={(draft) =>
                  updateComposer(picking ? "picker" : channel.id, { draft })
                }
                onSend={() => void (picking ? sendPicker() : send(channel.id))}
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
            ) : picking ? (
              <div className="new-message-empty">
                <div className="new-message-empty-copy">
                  <strong>Draft a message, without distractions</strong>
                  <p>Select a recipient to start a message.</p>
                </div>
                <div className="composer-area">
                  <div className="composer">
                    <div className="formatting-tools" aria-hidden="true">
                      B　I　U　S　¶　↗
                    </div>
                    <textarea
                      aria-label="Message (select a recipient first)"
                      placeholder="Start a new message"
                      value={composer.draft}
                      onChange={(event) =>
                        updateComposer("picker", { draft: event.target.value })
                      }
                      rows={1}
                    />
                    <div className="composer-actions">
                      <span className="plain-text-badge">Aa</span>
                    </div>
                  </div>
                </div>
              </div>
            ) : (
              <div className="state-panel">
                <h1>Channel unavailable</h1>
                <p role="alert">
                  This channel does not exist or is not accessible. Choose a
                  channel from the sidebar.
                </p>
              </div>
            )}
          </>
        )}
      </main>
      {dmUnknown ? (
        <div className="management-error" role="alert">
          {dmError}{" "}
          <button onClick={() => window.location.reload()}>Reload</button>
        </div>
      ) : null}
      {managementError && !(channelDirectory && createChannel) ? (
        <div className="management-error" role="alert">
          {managementError}{" "}
          {managementUnknown ? (
            <button onClick={() => window.location.reload()}>Reload</button>
          ) : (
            <button onClick={() => setManagementError("")}>Dismiss</button>
          )}
        </div>
      ) : null}
      {details && channel && workspace ? (
        <Details
          key={channel.id}
          channel={channel}
          users={workspace.users}
          currentUserId={workspace.userId}
          worldTime={workspace.worldTime}
          initialMembers={details === "members"}
          onClose={() => setDetails(undefined)}
          onMessage={messagePerson}
          existingDm={existingDm}
          onManage={manage}
          managementError={managementError}
          managementUnknown={managementUnknown}
        />
      ) : null}
    </div>
  );
}

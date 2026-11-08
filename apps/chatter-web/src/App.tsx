import { useEffect, useRef, useState, type MouseEvent } from "react";
import "./channel-management.css";
import "./drafts.css";
import {
  ApiRejection,
  isInvalidScheduleTime,
  loadWorkspace,
  manageChannel,
  replacePrivateChannel,
  loadReplies,
  mutateReaction,
  updateMessage,
  deleteMessage,
  openDm,
  setGroupName as saveGroupName,
  postMessage,
  type Channel,
  type Message,
  type Reaction,
  type Workspace,
  type ScheduledItem,
} from "./api";
import { ChannelView } from "./ChannelView";
import type { MessageMutation } from "./MessageEditor";
import { People } from "./People";
import { Details } from "./Details";
import { CreateChannel } from "./CreateChannel";
import { RecipientPicker } from "./RecipientPicker";
import type { ReactionControls } from "./Reactions";
import { Icon, Unavailable } from "./icons";
import { Drafts } from "./Drafts";
import { DraftStatus, useDrafts } from "./useDrafts";
import { useComposeDrafts } from "./useComposeDrafts";
import { RichEditor } from "./RichEditor";
import { hasRichContent, type RichBlocks } from "./rich-text";
import { ScheduleButton, scheduledTime, useScheduled } from "./Scheduling";

function selectedFromUrl(): string | null {
  return new URLSearchParams(window.location.search).get("channel");
}
type ComposeState = {
  draft: string;
  blocks: RichBlocks | null;
  pending: boolean;
  error: string;
  confirmed: Message[];
};
const emptyComposer: ComposeState = {
  draft: "",
  blocks: null,
  pending: false,
  error: "",
  confirmed: [],
};

export function App() {
  const drafts = useDrafts();
  const scheduled = useScheduled();
  const [draftsScheduled, setDraftsScheduled] = useState(false);
  const [scheduleNotice, setScheduleNotice] = useState("");
  const [editOptions, setEditOptions] = useState(false);
  const [composeId, setComposeId] = useState(
    () =>
      new URLSearchParams(window.location.search).get("compose") ??
      crypto.randomUUID(),
  );
  const composeDrafts = useComposeDrafts(
    new URLSearchParams(window.location.search).get("view") === "compose"
      ? composeId
      : undefined,
  );
  const activeComposeId = useRef(composeId);
  activeComposeId.current = composeId;
  const composeEntry = composeDrafts.get(composeId);
  const composeDraft = composeEntry.current;
  const pickerKey = `compose:${composeId}`;
  const [showDrafts, setShowDrafts] = useState(
    () => new URLSearchParams(window.location.search).get("view") === "drafts",
  );
  const [draftThread, setDraftThread] = useState<string | undefined>(
    () =>
      new URLSearchParams(window.location.search).get("thread") ?? undefined,
  );
  const [workspace, setWorkspace] = useState<Workspace>();
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [selected, setSelected] = useState(selectedFromUrl);
  const [picking, setPicking] = useState(
    () => new URLSearchParams(window.location.search).get("view") === "compose",
  );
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
  const recipients = composeDraft.users;
  const groupName = composeDraft.name;
  const pickerTarget = composeDraft.channel || undefined;
  const recipientKey = useRef("");
  const recipientTargetKey = pickerTarget
    ? `channel:${pickerTarget}`
    : JSON.stringify([...recipients].sort());
  recipientKey.current = recipientTargetKey;
  const [pickerPreview, setPickerPreview] = useState<{
    key: string;
    channel: string | null | undefined;
  }>({ key: "", channel: undefined });
  const pickerChannel =
    pickerPreview.key === recipientTargetKey
      ? pickerPreview.channel
      : undefined;
  function setPickerChannel(channel: string | null | undefined) {
    setPickerPreview({ key: recipientTargetKey, channel });
  }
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
      : {
          ...message,
          text: patch.text,
          blocks: patch.blocks ?? null,
          edited: patch.edited,
        };
  }
  async function changeMessage(
    channel: string,
    message: Message,
    text?: string,
    blocks: RichBlocks | null = null,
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
          : await updateMessage(channel, message.ts, text, blocks);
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
      setShowDrafts(
        new URLSearchParams(window.location.search).get("view") === "drafts",
      );
      setDraftThread(
        new URLSearchParams(window.location.search).get("thread") ?? undefined,
      );
      setDirectory(
        new URLSearchParams(window.location.search).get("view") === "people",
      );
      const compose = new URLSearchParams(window.location.search).get(
        "compose",
      );
      if (compose) setComposeId(compose);
      setPicking(
        new URLSearchParams(window.location.search).get("view") === "compose",
      );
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
  function navigateChannel(channel: Channel, thread?: string) {
    navigationGeneration.current++;
    setShowDrafts(false);
    setDraftThread(thread);
    setPicking(false);
    setDirectory(false);
    setChannelDirectory(false);
    setDetails(undefined);
    const url = new URL(window.location.href);
    url.searchParams.set("channel", channel.id);
    url.searchParams.delete("view");
    url.searchParams.delete("compose");
    if (thread) url.searchParams.set("thread", thread);
    else url.searchParams.delete("thread");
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
    const state = {
      ...(composers[key] ?? emptyComposer),
      draft: picker
        ? (composers[key]?.draft ?? "")
        : drafts.get(channel, threadTs).text,
      blocks: picker
        ? (composers[key]?.blocks ?? null)
        : drafts.get(channel, threadTs).blocks,
    };
    if (!hasRichContent(state.draft, state.blocks) || pending.current.has(key))
      return;
    pending.current.add(key);
    updateComposer(key, { pending: true, error: "" });
    try {
      const posted = picker
        ? await postMessage(channel, state.draft, threadTs)
        : await drafts.send(channel, state.draft, threadTs, state.blocks);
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

  async function scheduleMessage(
    channelId: string,
    thread: string,
    picker: boolean,
    when: { date: string; time: string },
  ) {
    const key = picker
      ? pickerKey
      : thread
        ? JSON.stringify([channelId, thread])
        : channelId;
    if (pending.current.has(key))
      throw new Error("Action already in progress.");
    pending.current.add(key);
    updateComposer(key, { pending: true, error: "" });
    setScheduleNotice("");
    try {
      if (picker) {
        const navigation = navigationGeneration.current;
        const submittedId = composeId;
        const generation = composeDrafts.get(submittedId).generation;
        const expected = {
          ...composeDrafts.get(submittedId).current,
          users: [...composeDrafts.get(submittedId).current.users],
        };
        if (
          (!expected.channel && !expected.users.length) ||
          !hasRichContent(expected.text, expected.blocks)
        )
          throw new Error("Select a recipient and enter a message.");
        await composeDrafts.consume(submittedId, expected, "schedule", when);
        await refreshWorkspace(new AbortController().signal).catch(() => {
          setScheduleNotice(
            "Message scheduled, but conversations could not be refreshed. Reload to update the sidebar.",
          );
        });
        if (
          navigation === navigationGeneration.current &&
          submittedId === activeComposeId.current &&
          generation === composeDrafts.get(submittedId).generation
        )
          showScheduled();
      } else {
        const value = drafts.get(channelId, thread);
        await drafts.schedule(
          channelId,
          value.text,
          thread,
          value.blocks,
          when,
        );
      }
      void scheduled.refresh().catch(() => {});
    } catch (reason) {
      if (!isInvalidScheduleTime(reason))
        setScheduleNotice(
          "Schedule not confirmed. Your text is kept; check Scheduled before trying again.",
        );
      throw reason;
    } finally {
      pending.current.delete(key);
      updateComposer(key, { pending: false });
    }
  }
  function showScheduled() {
    navigationGeneration.current++;
    setDraftsScheduled(true);
    setShowDrafts(true);
    setPicking(false);
    setDirectory(false);
    setChannelDirectory(false);
    const url = new URL(window.location.href);
    url.searchParams.set("view", "drafts");
    url.searchParams.delete("compose");
    window.history.pushState(null, "", url);
    void scheduled.refresh().catch(() => {});
  }
  async function editQueued(item: ScheduledItem) {
    const cached = composeDrafts.get(item.id);
    if (
      cached.error &&
      cached.current.scheduled_id === item.id &&
      !cached.current.deleted
    ) {
      openCompose(item.id);
      return;
    }
    await composeDrafts.adoptScheduled(item.id, item.revision);
    openCompose(item.id);
  }
  async function editScheduledAction(operation: "update" | "send" | "cancel") {
    const id = composeId;
    const navigation = navigationGeneration.current;
    const generation = composeDrafts.get(id).generation;
    const expected = {
      ...composeDrafts.get(id).current,
      users: [...composeDrafts.get(id).current.users],
    };
    if (pending.current.has(pickerKey)) return;
    pending.current.add(pickerKey);
    setDmPending(true);
    setDmError("");
    try {
      await composeDrafts.consume(id, expected, operation);
      setEditOptions(false);
      if (
        navigation === navigationGeneration.current &&
        id === activeComposeId.current &&
        generation === composeDrafts.get(id).generation
      )
        showScheduled();
      void refreshWorkspace(new AbortController().signal).catch(() => {});
    } catch {
      setDmError(
        "Scheduled action not confirmed. Your text is kept; check Scheduled before trying again.",
      );
    } finally {
      pending.current.delete(pickerKey);
      setDmPending(false);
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
  useEffect(() => {
    if (!picking || composeDrafts.loading || composeDrafts.loadError) return;
    const draft = composeDrafts.get(composeId).current;
    setPickerChannel(draft.channel || undefined);
    if (draft.users.length && !draft.channel) void previewDm(draft.users);
    else previewGeneration.current++;
  }, [
    picking,
    composeId,
    recipientTargetKey,
    composeDrafts.loading,
    composeDrafts.loadError,
  ]);
  async function sendPicker() {
    if (
      (!recipients.length && !pickerTarget) ||
      !hasRichContent(composeDraft.text, composeDraft.blocks) ||
      pending.current.has(pickerKey) ||
      dmUnknown ||
      composeEntry.error
    )
      return;
    const draftId = composeId;
    const key = recipientKey.current;
    const navigation = navigationGeneration.current;
    const expected = { ...composeDraft, users: [...composeDraft.users] };
    pending.current.add(pickerKey);
    setDmPending(true);
    setDmError("");
    updateComposer(pickerKey, { pending: true, error: "" });
    let sent: Message | undefined;
    try {
      const { channel: id, posted } = await composeDrafts.send(
        draftId,
        expected,
      );
      sent = posted;
      if (expected.name.trim()) refreshMetadataHistory(id);
      setComposers((previous) => ({
        ...previous,
        [pickerKey]: {
          ...(previous[pickerKey] ?? emptyComposer),
          pending: false,
        },
        [id]: {
          ...(previous[id] ?? emptyComposer),
          confirmed: [
            ...(previous[id]?.confirmed ?? []).filter(
              (message) => message.ts !== posted.ts,
            ),
            posted,
          ],
        },
      }));
      await refreshWorkspace(new AbortController().signal);
      if (
        navigation !== navigationGeneration.current ||
        key !== recipientKey.current ||
        draftId !== activeComposeId.current
      )
        return;
      previewGeneration.current++;
      const url = new URL(window.location.href);
      url.searchParams.set("channel", id);
      url.searchParams.delete("view");
      url.searchParams.delete("compose");
      window.history.pushState(null, "", url);
      setSelected(id);
      setPickerChannel(id);
      setPicking(false);
    } catch (reason) {
      if (
        draftId !== activeComposeId.current ||
        navigation !== navigationGeneration.current
      )
        return;
      if (sent) {
        const posted = sent;
        setComposers((previous) => ({
          ...previous,
          [pickerKey]: {
            ...(previous[pickerKey] ?? emptyComposer),
            confirmed: [posted],
          },
        }));
      }
      setDmUnknown(true);
      setDmError(
        sent
          ? "Message sent, but refresh failed. Reload to see the current state."
          : reason instanceof ApiRejection
            ? `Send rejected: ${reason.message}. The message was not sent. Reload before trying again.`
            : "Send outcome unknown. Reload and check history before trying again; the message and name may have been saved.",
      );
    } finally {
      pending.current.delete(pickerKey);
      updateComposer(pickerKey, { pending: false });
      if (draftId === activeComposeId.current) setDmPending(false);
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
  function openCompose(id: string) {
    navigationGeneration.current++;
    setComposeId(id);
    previewGeneration.current++;
    setPickerChannel(undefined);
    setDetails(undefined);
    setChannelDirectory(false);
    setDirectory(false);
    setShowDrafts(false);
    setDmError("");
    setDmUnknown(false);
    setDmPending(false);
    setPickerVersion((version) => version + 1);
    setPicking(true);
    const url = new URL(window.location.href);
    url.searchParams.set("view", "compose");
    url.searchParams.set("compose", id);
    url.searchParams.delete("thread");
    window.history.pushState(null, "", url);
  }
  function startCompose(users: string[] = []) {
    const id = crypto.randomUUID();
    composeDrafts.change(id, { users });
    openCompose(id);
  }
  function messagePerson(id: string) {
    startCompose([id]);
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
  const draftCount =
    drafts
      .list()
      .filter((value) =>
        workspace?.channels.some(
          (item) =>
            item.id === value.saved.channel &&
            item.is_member &&
            !item.is_archived,
        ),
      ).length + composeDrafts.list().length;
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
  const editingScheduled =
    !scheduled.error && scheduled.data && composeDraft.scheduled_id
      ? scheduled.data.messages.find(
          (item) =>
            item.id === composeDraft.scheduled_id &&
            item.revision === composeDraft.scheduled_revision,
        )
      : undefined;
  const composer = picking
    ? {
        ...(composers[pickerKey] ?? emptyComposer),
        pending: Boolean(composers[pickerKey]?.pending) || composeDraft.deleted,
        sendDisabled: Boolean(composeEntry.error),
        draft: composeDraft.text,
        blocks: composeDraft.blocks,
        confirmed: channel ? (composers[channel.id]?.confirmed ?? []) : [],
      }
    : channel
      ? {
          ...(composers[channel.id] ?? emptyComposer),
          sendDisabled: Boolean(drafts.get(channel.id).error),
          draft: drafts.get(channel.id).text,
          blocks: drafts.get(channel.id).blocks,
        }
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
          <button aria-label="New message" onClick={() => startCompose()}>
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
            <button
              aria-label="Drafts & sent"
              aria-current={showDrafts ? "page" : undefined}
              aria-description={`${draftCount} saved drafts`}
              onClick={() => {
                navigationGeneration.current++;
                setDraftsScheduled(false);
                setShowDrafts(true);
                setPicking(false);
                setDirectory(false);
                setChannelDirectory(false);
                const url = new URL(window.location.href);
                url.searchParams.set("view", "drafts");
                window.history.pushState(null, "", url);
              }}
            >
              <Icon name="compose" />
              Drafts &amp; sent{" "}
              {draftCount ? (
                <span className="draft-count" aria-hidden="true">
                  {draftCount}
                </span>
              ) : null}
            </button>
            <Unavailable name="Huddles">
              <Icon name="headphones" />
              Huddles
            </Unavailable>
            <button
              onClick={() => {
                navigationGeneration.current++;
                setChannelDirectory(false);
                setDirectory(true);
                setShowDrafts(false);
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
              setShowDrafts(false);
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
            <button onClick={() => startCompose()}>New direct message</button>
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
        ) : drafts.loadError || composeDrafts.loadError ? (
          <div className="state-panel">
            <p role="alert">{drafts.loadError || composeDrafts.loadError}</p>
            <button
              onClick={() =>
                drafts.loadError ? drafts.retry() : composeDrafts.retry()
              }
            >
              Retry saved drafts
            </button>
          </div>
        ) : !workspace || drafts.loading || composeDrafts.loading ? (
          <div className="state-panel" role="status">
            Loading workspace…
          </div>
        ) : showDrafts ? (
          <Drafts
            drafts={drafts}
            composeDrafts={composeDrafts}
            workspace={workspace}
            onOpen={navigateChannel}
            onOpenCompose={openCompose}
            scheduled={scheduled}
            initialScheduled={draftsScheduled}
            onEditScheduled={editQueued}
            onCancelScheduled={async (item) => {
              await composeDrafts.cancelRow(item.id, item.revision);
            }}
          />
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
        ) : picking &&
          composeDraft.deleted &&
          !dmPending &&
          !composers[pickerKey]?.confirmed.length ? (
          <div className="state-panel">
            <h1>Draft unavailable</h1>
            <p role="alert">This draft has already been sent or deleted.</p>
            <button onClick={() => startCompose()}>Start a new message</button>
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
                  busy={
                    dmPending || dmUnknown || Boolean(composeDraft.scheduled_id)
                  }
                  groupName={groupName}
                  onGroupName={(name) =>
                    composeDrafts.change(composeId, { name })
                  }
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
                    composeDrafts.change(composeId, {
                      users: ids,
                      channel: target ?? "",
                      ...(nextKey !== recipientKey.current
                        ? { name: "", expected_name: "" }
                        : {}),
                    });
                    recipientKey.current = nextKey;
                    setDmError("");
                  }}
                />
                <DraftStatus
                  value={composeEntry}
                  onRecover={(replace) =>
                    void composeDrafts.recover(composeId, replace)
                  }
                />
                {dmPending ? <p role="status">Opening conversation…</p> : null}
                {dmError && !dmUnknown ? <p role="alert">{dmError}</p> : null}
              </>
            ) : null}
            {channel ? (
              <ChannelView
                key={JSON.stringify([channel.id, draftThread])}
                initialThread={picking ? undefined : draftThread}
                embedded={picking}
                prospective={picking && pickerChannel == null}
                channel={channel}
                users={workspace.users}
                channels={workspace.channels}
                currentUserId={workspace.userId}
                worldTime={workspace.worldTime}
                resolveMessage={(message) =>
                  resolveMessage(channel.id, message)
                }
                messageMutation={(ts) =>
                  messageMutations[reactionKey(channel.id, ts)]
                }
                onChangeMessage={(message, text, blocks) =>
                  changeMessage(channel.id, message, text, blocks)
                }
                onMessageChannel={(id) => {
                  const target = workspace.channels.find(
                    (item) => item.id === id,
                  );
                  if (target) navigateChannel(target);
                }}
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
                composer={{
                  ...composer,
                  draftStatus: picking ? (
                    composeDraft.scheduled_id ? (
                      <div className="scheduled-edit-banner">
                        <Icon name="clock" />
                        <span>
                          {editingScheduled && scheduled.data
                            ? `Your message will be sent ${scheduledTime(editingScheduled.post_at, scheduled.data)}.`
                            : "Scheduled send time unavailable."}{" "}
                          <button type="button" onClick={showScheduled}>
                            See all scheduled messages
                          </button>
                        </span>
                      </div>
                    ) : undefined
                  ) : (
                    <DraftStatus
                      value={drafts.get(channel.id)}
                      onRecover={(replace) =>
                        void drafts.recover(channel.id, "", replace)
                      }
                    />
                  ),
                }}
                onDraft={(draft, blocks) =>
                  picking
                    ? composeDrafts.change(composeId, { text: draft, blocks })
                    : drafts.change(channel.id, draft, "", blocks)
                }
                onSend={() =>
                  void (picking
                    ? composeDraft.scheduled_id
                      ? editScheduledAction("update")
                      : sendPicker()
                    : send(channel.id))
                }
                scheduleAction={
                  !composeDraft.scheduled_id || !picking ? (
                    <ScheduleButton
                      clock={scheduled.data}
                      disabled={
                        composer.pending ||
                        !channel.is_member ||
                        channel.is_archived ||
                        !hasRichContent(composer.draft, composer.blocks) ||
                        Boolean(
                          picking
                            ? composeEntry.error
                            : drafts.get(channel.id).error,
                        )
                      }
                      onSchedule={(when) =>
                        scheduleMessage(channel.id, "", picking, when)
                      }
                    />
                  ) : undefined
                }
                editActions={
                  picking && composeDraft.scheduled_id ? (
                    <>
                      <button
                        type="submit"
                        className="schedule-primary"
                        disabled={
                          composer.pending || Boolean(composeEntry.error)
                        }
                      >
                        Save changes
                      </button>
                      <div className="edit-schedule-options">
                        <button
                          type="button"
                          aria-expanded={editOptions}
                          onClick={() => setEditOptions(!editOptions)}
                        >
                          Message options
                        </button>
                        {editOptions ? (
                          <div className="edit-schedule-menu">
                            <button
                              type="button"
                              disabled={
                                dmPending || Boolean(composeEntry.error)
                              }
                              onClick={() => void editScheduledAction("send")}
                            >
                              Send now
                            </button>
                            <button
                              type="button"
                              disabled={
                                dmPending || Boolean(composeEntry.error)
                              }
                              onClick={() => void editScheduledAction("cancel")}
                            >
                              Save to drafts
                            </button>
                          </div>
                        ) : null}
                      </div>
                    </>
                  ) : undefined
                }
                threadScheduleAction={(ts) => (
                  <ScheduleButton
                    clock={scheduled.data}
                    disabled={
                      !channel.is_member ||
                      channel.is_archived ||
                      Boolean(
                        composers[JSON.stringify([channel.id, ts])]?.pending,
                      ) ||
                      Boolean(drafts.get(channel.id, ts).error) ||
                      !hasRichContent(
                        drafts.get(channel.id, ts).text,
                        drafts.get(channel.id, ts).blocks,
                      )
                    }
                    onSchedule={(when) =>
                      scheduleMessage(channel.id, ts, false, when)
                    }
                  />
                )}
                threadParent={(ts) =>
                  threadParents[JSON.stringify([channel.id, ts])]
                }
                onThreadParent={(parent) => rememberParent(channel.id, parent)}
                threadComposer={(ts) => ({
                  ...(composers[JSON.stringify([channel.id, ts])] ??
                    emptyComposer),
                  sendDisabled: Boolean(drafts.get(channel.id, ts).error),
                  draft: drafts.get(channel.id, ts).text,
                  blocks: drafts.get(channel.id, ts).blocks,
                  draftStatus: (
                    <DraftStatus
                      value={drafts.get(channel.id, ts)}
                      onRecover={(replace) =>
                        void drafts.recover(channel.id, ts, replace)
                      }
                    />
                  ),
                })}
                onThreadDraft={(ts, draft, blocks) =>
                  drafts.change(channel.id, draft, ts, blocks)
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
                    <RichEditor
                      currentUserId={workspace.userId}
                      label="Message (select a recipient first)"
                      placeholder="Start a new message"
                      text={composer.draft}
                      blocks={composer.blocks}
                      users={workspace.users}
                      channels={workspace.channels}
                      onChange={(text, blocks) =>
                        composeDrafts.change(composeId, { text, blocks })
                      }
                    />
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
      {scheduleNotice ? (
        <div className="management-error" role="alert">
          {scheduleNotice}{" "}
          <button onClick={showScheduled}>Check Scheduled</button>{" "}
          <button onClick={() => setScheduleNotice("")}>Dismiss</button>
        </div>
      ) : null}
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

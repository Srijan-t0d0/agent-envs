import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type MouseEvent,
} from "react";
import "./channel-management.css";
import { ChannelBrowser } from "./ChannelBrowser";
import { SidebarResizer } from "./SidebarResizer";
import "./drafts.css";
import {
  ApiRejection,
  isInvalidScheduleTime,
  loadWorkspace,
  manageChannel,
  replacePrivateChannel,
  loadReplies,
  loadHistory,
  forwardMessage,
  scheduleForwardMessage,
  matchesForwardSchedule,
  sendScheduled,
  mutateReaction,
  updateMessage,
  deleteMessage,
  openDm,
  setGroupName as saveGroupName,
  postMessage,
  loadUpdates,
  markConversation,
  markThread,
  tsBefore,
  type ReadState,
  type Channel,
  type Message,
  type Reaction,
  type Workspace,
  type ScheduledItem,
  type ForwardSnapshot,
  type MessageTarget,
  type ForwardScheduleIntent,
} from "./api";
import { ChannelView } from "./ChannelView";
import { Activity } from "./Activity";
import { SavedView, TodosView } from "./Later";
import { ThreadsView } from "./ThreadsView";
import { AgentsAndTools, DirectMessages } from "./DirectMessages";
import { type PendingFile } from "./Attachments";
import { FilesView } from "./Files";
import { deleteFile, uploadFile } from "./api";
import { Forwarding } from "./Forwarding";
import type { MessageMutation } from "./MessageEditor";
import { DirectoryTabs, People } from "./People";
import {
  IdentityLayer,
  SelfMenu,
  profileModal,
  type IdentityModal,
} from "./Identity";
import {
  applyPreferences,
  personName,
  setPreferencesSink,
} from "./identity-display";
import { HelpButton, HistoryControls, Rail, type RailTabId } from "./Rail";
import { useGlobalShortcuts } from "./shortcuts";
import {
  SearchDialog,
  SearchBox,
  SearchResults,
  clearSearchParams,
  type SearchActions,
} from "./Search";
import { Details } from "./Details";
import { Sidebar, type SidebarCurrent } from "./Sidebar";
import { CreateChannel } from "./CreateChannel";
import { InvitePeople } from "./InvitePeople";
import { RecipientPicker } from "./RecipientPicker";
import type { ReactionControls } from "./Reactions";
import { Icon } from "./icons";
import { Drafts, type OutgoingTab } from "./Drafts";
import { DraftStatus, useDrafts } from "./useDrafts";
import { useComposeDrafts } from "./useComposeDrafts";
import { RichEditor } from "./RichEditor";
import {
  containsMessageLink,
  hasRichContent,
  type RichBlocks,
} from "./rich-text";
import { ScheduleButton, scheduledTime, useScheduled } from "./Scheduling";

function ForwardLinkUnavailable({
  onClose,
  onRestoreFocus,
  onRetry,
}: {
  onClose(): void;
  onRestoreFocus(): void;
  onRetry?(): void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => {
      if (element?.open) element.close();
      onRestoreFocus();
    };
  }, []);
  return (
    <dialog
      ref={dialog}
      className="forward-dialog"
      aria-labelledby="forward-link-error"
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <h2 id="forward-link-error">
        {onRetry
          ? "Could not read this link"
          : "We’re unable to open this link"}
      </h2>
      <p>
        {onRetry
          ? "The message has not been checked. Try reading it again."
          : "This link opens a message or conversation that you don’t have access to, or that’s been deleted."}
      </p>
      {onRetry ? (
        <button type="button" onClick={onRetry}>
          Retry
        </button>
      ) : null}
      <button type="button" autoFocus onClick={onClose}>
        Close
      </button>
    </dialog>
  );
}

class MissingMessageTarget extends Error {}
class UnconfirmedMessageTargetRead extends Error {}

async function readForwardTarget(
  channel: string,
  ts: string,
  thread: string | null,
  signal?: AbortSignal,
): Promise<Message> {
  let cursor = "";
  let parent: string | undefined;
  let candidate: Message | undefined;
  let liveChild = false;
  const seen = new Set<string>();
  do {
    const page = await loadReplies(channel, ts, cursor, signal).catch(
      (reason) => {
        if (
          reason instanceof ApiRejection &&
          reason.message === "thread_not_found"
        )
          throw new MissingMessageTarget();
        if (!(reason instanceof ApiRejection))
          throw new UnconfirmedMessageTargetRead();
        throw reason;
      },
    );
    if (!parent) {
      const first = page.messages[0];
      if (!first || first.thread_ts !== first.ts)
        throw new Error("unavailable");
      parent = first.ts;
      if (thread === null ? parent !== ts : parent !== thread)
        throw new Error("unavailable");
    }
    for (const row of page.messages) {
      if (row.thread_ts !== parent) throw new Error("unavailable");
      if (row.ts === ts) candidate = row;
      if (row.ts !== parent && !row.deleted) liveChild = true;
    }
    cursor = page.nextCursor;
    if (cursor && seen.has(cursor)) throw new Error("unavailable");
    if (cursor) seen.add(cursor);
  } while (
    cursor &&
    (!candidate || (candidate.deleted && ts === parent && !liveChild))
  );
  if (
    !candidate ||
    (candidate.deleted &&
      !((thread === null || thread === ts) && parent === ts && liveChild))
  )
    throw new MissingMessageTarget();
  if (ts !== parent && thread !== parent) throw new Error("unavailable");
  return candidate;
}

function outgoingTabFromUrl(): OutgoingTab {
  const tab = new URLSearchParams(window.location.search).get("tab");
  return tab === "sent" || tab === "scheduled" ? tab : "drafts";
}
/** Batch 6: "todos" for ?view=todos (and the legacy ?view=later), "saved" for ?view=saved. */
function laterFromUrl(): "todos" | "saved" | null {
  const url = new URL(window.location.href);
  const view = url.searchParams.get("view");
  if (view === "later") {
    // Old links keep working: redirect ?view=later to ?view=todos in place.
    url.searchParams.set("view", "todos");
    window.history.replaceState(window.history.state, "", url);
    return "todos";
  }
  return view === "todos" || view === "saved" ? view : null;
}
function searchFromUrl(): string | null {
  const params = new URLSearchParams(window.location.search);
  return params.get("view") === "search" ? (params.get("q") ?? "") : null;
}
function selectedFromUrl(): string | null {
  return new URLSearchParams(window.location.search).get("channel");
}
const noForwardRows: Message[] = [];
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

function SendConfirmation({
  destination,
  busy,
  blocked,
  onClose,
  onSend,
  onRestoreFocus,
}: {
  destination: string;
  busy: boolean;
  blocked: boolean;
  onClose(): void;
  onRestoreFocus(): void;
  onSend(): void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => {
      if (element?.open) element.close();
      onRestoreFocus();
    };
  }, []);
  return (
    <dialog
      ref={dialog}
      className="draft-delete"
      aria-label="Send now?"
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) onClose();
      }}
    >
      <header>
        <h2>Send now?</h2>
        <button aria-label="Close" disabled={busy} onClick={onClose}>
          ×
        </button>
      </header>
      <p>Are you sure you want to send this message to {destination} now?</p>
      {blocked ? (
        <p role="alert">
          Send not available. Close and check the draft or Scheduled before
          trying again.
        </p>
      ) : null}
      <div className="draft-delete-actions">
        <button disabled={busy} onClick={onClose}>
          Send Later
        </button>
        <button disabled={busy} onClick={onClose}>
          Cancel
        </button>
        <button
          disabled={busy || blocked}
          className="schedule-primary"
          onClick={onSend}
        >
          Send Now
        </button>
      </div>
    </dialog>
  );
}

export function App() {
  const drafts = useDrafts();
  const scheduled = useScheduled();
  const [outgoingTab, setOutgoingTab] =
    useState<OutgoingTab>(outgoingTabFromUrl);
  const [scheduleNotice, setScheduleNotice] = useState("");
  const [editOptions, setEditOptions] = useState(false);
  const editOptionsTrigger = useRef<HTMLButtonElement>(null);
  const [sendConfirmation, setSendConfirmation] = useState<{
    id: string;
    scheduledId: string;
    navigation: number;
    destination: string;
    opener: HTMLButtonElement | null;
  }>();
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
  // Set only when a channel draft is opened from Drafts (Slack focuses it).
  const [focusDraftComposer, setFocusDraftComposer] = useState(false);
  const [draftThread, setDraftThread] = useState<string | undefined>(
    () =>
      new URLSearchParams(window.location.search).get("thread") ?? undefined,
  );
  const [messageTarget, setMessageTarget] = useState(() =>
    new URLSearchParams(window.location.search).get("message"),
  );
  const [validatedMessageEpoch, setValidatedMessageEpoch] = useState(-1);
  const [failedMessageEpoch, setFailedMessageEpoch] = useState(-1);
  const [messageReadError, setMessageReadError] = useState(-1);
  const [messageReadAttempt, setMessageReadAttempt] = useState(0);
  const [workspace, setWorkspace] = useState<Workspace>();
  // V7: apply the signed-in user's preferences before any child renders.
  if (workspace) applyPreferences(workspace.preferences);
  const [identityModal, setIdentityModal] = useState<IdentityModal>();
  const [identityVersion, setIdentityVersion] = useState(0);
  // Batch 7: preferences saved outside the Preferences dialog (VIP toggles).
  useEffect(() => {
    setPreferencesSink((preferences) =>
      setWorkspace((old) => (old ? { ...old, preferences } : old)),
    );
    return () => setPreferencesSink(undefined);
  }, []);
  function identityChanged() {
    setIdentityModal(undefined);
    setIdentityVersion((value) => value + 1);
    void refreshWorkspace(new AbortController().signal).catch(() => undefined);
  }
  // Batch 5: slash commands (/status, /away, /dnd) change identity outside App.
  useEffect(() => {
    const onChanged = () => {
      setIdentityVersion((value) => value + 1);
      void refreshWorkspace(new AbortController().signal).catch(
        () => undefined,
      );
    };
    window.addEventListener("chatter:workspace-changed", onChanged);
    return () =>
      window.removeEventListener("chatter:workspace-changed", onChanged);
  }, []);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [selected, setSelected] = useState(selectedFromUrl);
  const [picking, setPicking] = useState(
    () => new URLSearchParams(window.location.search).get("view") === "compose",
  );
  const [channelDirectory, setChannelDirectory] = useState(false);
  const [createChannel, setCreateChannel] = useState(false);
  // B1 (CH1/CH9): the "Add people to channel" dialog after Create / intro card.
  const [addPeopleTo, setAddPeopleTo] = useState<{
    id: string;
    afterCreate: boolean;
  }>();
  useEffect(() => {
    const onAdd = (event: Event) =>
      setAddPeopleTo({
        id: String((event as CustomEvent).detail),
        afterCreate: false,
      });
    const onPrefs = () => setIdentityModal("preferences");
    // B1 (CH7): Details › "Add people to this conversation" opened a group DM.
    const onOpen = (event: Event) =>
      void openConversationRef.current(String((event as CustomEvent).detail));
    window.addEventListener("chatter:add-people", onAdd);
    window.addEventListener("chatter:open-preferences", onPrefs);
    window.addEventListener("chatter:open-conversation", onOpen);
    return () => {
      window.removeEventListener("chatter:add-people", onAdd);
      window.removeEventListener("chatter:open-preferences", onPrefs);
      window.removeEventListener("chatter:open-conversation", onOpen);
    };
  }, []);
  const openConversationRef = useRef(async (_id: string) => {});
  openConversationRef.current = async (id: string) => {
    const updated = await refreshWorkspace(new AbortController().signal);
    const target = updated.channels.find((c) => c.id === id);
    if (target) navigateChannel(target);
  };
  const createChannelButton = useRef<HTMLButtonElement>(null);
  const [channelName, setChannelName] = useState("");
  const [privateChannel, setPrivateChannel] = useState(false);
  const [channelSearch, setChannelSearch] = useState("");
  const [managementError, setManagementError] = useState("");
  const [managementPending, setManagementPending] = useState(false);
  const [managementUnknown, setManagementUnknown] = useState(false);
  const [directory, setDirectory] = useState(
    () => new URLSearchParams(window.location.search).get("view") === "people",
  );
  const [details, setDetails] = useState<
    "about" | "members" | "settings" | "tabs"
  >();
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
  const [forward, setForward] = useState<{
    snapshot: ForwardSnapshot;
    sourceChannel: string;
    sourceTs: string;
    sourceThreadTs: string | null;
    sourceKind: "im" | "channel";
    sourcePrivate: boolean;
    navigation: number;
    context: number;
    opener: HTMLElement | null;
  }>();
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
  const [channelNavigationEpoch, setChannelNavigationEpoch] = useState(0);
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
  const appMounted = useRef(true);
  useEffect(() => {
    appMounted.current = true;
    return () => {
      appMounted.current = false;
    };
  }, []);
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
  async function openForwardSource(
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
  const previewGeneration = useRef(0);
  const workspaceGeneration = useRef(0);
  async function refreshWorkspace(signal: AbortSignal) {
    const generation = ++workspaceGeneration.current;
    const value = await loadWorkspace(signal);
    if (generation === workspaceGeneration.current) setWorkspace(value);
    return value;
  }
  const [composers, setComposers] = useState<Record<string, ComposeState>>({});
  // V4 lean: pending uploads per composer key; a file posts only on send.
  const [attachments, setAttachments] = useState<Record<string, PendingFile[]>>(
    {},
  );
  const attachmentsRef = useRef(attachments);
  attachmentsRef.current = attachments;
  const removedUploads = useRef(new Set<string>());
  const uploadSeq = useRef(0);
  function attachFiles(key: string, files: File[]) {
    const items = files.map((file) => ({
      localId: `u${++uploadSeq.current}`,
      name: file.name,
      size: file.size,
      status: "uploading" as const,
    }));
    setAttachments((old) => ({
      ...old,
      [key]: [...(old[key] ?? []), ...items],
    }));
    items.forEach((item, index) => {
      const update = (patch: Partial<PendingFile>) =>
        setAttachments((old) => ({
          ...old,
          [key]: (old[key] ?? []).map((row) =>
            row.localId === item.localId ? { ...row, ...patch } : row,
          ),
        }));
      uploadFile(files[index]).then(
        (file) => {
          // Removed while uploading: delete it so no orphan remains.
          if (removedUploads.current.has(item.localId))
            void deleteFile(file.id).catch(() => {});
          else update({ status: "ready", file, size: file.size });
        },
        (reason: unknown) =>
          update({
            status: "error",
            error: reason instanceof Error ? reason.message : "Upload failed",
          }),
      );
    });
  }
  function removeAttachment(key: string, localId: string) {
    const item = attachmentsRef.current[key]?.find(
      (row) => row.localId === localId,
    );
    if (item?.status === "uploading") removedUploads.current.add(localId);
    if (item?.file) void deleteFile(item.file.id).catch(() => {});
    setAttachments((old) => ({
      ...old,
      [key]: (old[key] ?? []).filter((row) => row.localId !== localId),
    }));
  }
  function composerFiles(key: string) {
    return {
      files: attachments[key] ?? [],
      onAttach: (files: File[]) => attachFiles(key, files),
      onRemoveFile: (localId: string) => removeAttachment(key, localId),
    };
  }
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
  // V3 lean: read state, Activity and cross-client freshness via polling.
  const [unreads, setUnreads] = useState<Record<string, ReadState>>({});
  const [activityUnread, setActivityUnread] = useState(0);
  const [activityKey, setActivityKey] = useState(0);
  const [showActivity, setShowActivity] = useState(
    () =>
      new URLSearchParams(window.location.search).get("view") === "activity",
  );
  const [showFiles, setShowFiles] = useState(
    () => new URLSearchParams(window.location.search).get("view") === "files",
  );
  const [filesKey, setFilesKey] = useState(0);
  // Batch 6: To-dos rail view (?view=todos; ?view=later is an alias) and the
  // sidebar Saved view (?view=saved) share showLater; laterKind picks one.
  const [showLater, setShowLater] = useState(() => laterFromUrl() !== null);
  const [laterKind, setLaterKind] = useState<"todos" | "saved">(
    () => laterFromUrl() ?? "todos",
  );
  const [laterKey, setLaterKey] = useState(0);
  // Parity batch 3 (F1): Threads view (?view=threads). Other navigations
  // rewrite ?view=, so the URL decides whether it shows (like search).
  const [showThreads, setShowThreads] = useState(
    () => new URLSearchParams(window.location.search).get("view") === "threads",
  );
  const [threadsKey, setThreadsKey] = useState(0);
  // Slack's ⌘⇧T / Ctrl+Shift+T opens Threads.
  const openThreadsRef = useRef(() => {});
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (
        (event.metaKey || event.ctrlKey) &&
        event.shiftKey &&
        !event.altKey &&
        event.key.toLowerCase() === "t"
      ) {
        event.preventDefault();
        openThreadsRef.current();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  // Rail views: DMs (?view=dms) and the Agents & tools placeholder (?view=agents).
  const [showDms, setShowDms] = useState(
    () => new URLSearchParams(window.location.search).get("view") === "dms",
  );
  const [showAgents, setShowAgents] = useState(
    () => new URLSearchParams(window.location.search).get("view") === "agents",
  );
  // V5 lean: search results view (?view=search&q=) and the Cmd/Ctrl+K switcher.
  const [searchQuery, setSearchQuery] = useState<string | null>(() =>
    searchFromUrl(),
  );
  // A new search starts with fresh filters, even for the same query.
  const [searchKey, setSearchKey] = useState(0);
  const [switcher, setSwitcher] = useState(false);
  const switcherOpener = useRef<HTMLElement | null>(null);
  useEffect(() => {
    if (showDrafts || directory || channelDirectory || picking) {
      setShowFiles(false);
      setShowLater(false);
      setShowActivity(false);
      setShowDms(false);
      setShowAgents(false);
    }
  }, [showDrafts, directory, channelDirectory, picking]);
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
          refreshMetadataHistory(id);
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
        setActivityKey((value) => value + 1);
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
  function openFiles() {
    navigationGeneration.current++;
    setShowDms(false);
    setShowAgents(false);
    setShowFiles(true);
    setShowActivity(false);
    setShowLater(false);
    setShowDrafts(false);
    setPicking(false);
    setDirectory(false);
    setChannelDirectory(false);
    setDetails(undefined);
    setMessageTarget(null);
    setFilesKey((value) => value + 1);
    const url = new URL(window.location.href);
    url.searchParams.set("view", "files");
    url.searchParams.delete("message");
    url.searchParams.delete("thread");
    url.searchParams.delete("tab");
    window.history.pushState(null, "", url);
  }
  function openLater(kind: "todos" | "saved" = "todos") {
    navigationGeneration.current++;
    setShowDms(false);
    setShowAgents(false);
    setShowFiles(false);
    setShowActivity(false);
    setShowLater(true);
    setLaterKind(kind);
    setShowDrafts(false);
    setPicking(false);
    setDirectory(false);
    setChannelDirectory(false);
    setDetails(undefined);
    setMessageTarget(null);
    setLaterKey((value) => value + 1);
    const url = new URL(window.location.href);
    url.searchParams.set("view", kind);
    url.searchParams.delete("message");
    url.searchParams.delete("thread");
    url.searchParams.delete("tab");
    window.history.pushState(null, "", url);
  }
  function openRailView(view: "dms" | "agents") {
    navigationGeneration.current++;
    setShowFiles(false);
    setShowLater(false);
    setShowActivity(false);
    setShowDms(view === "dms");
    setShowAgents(view === "agents");
    setShowDrafts(false);
    setPicking(false);
    setDirectory(false);
    setChannelDirectory(false);
    setDetails(undefined);
    setMessageTarget(null);
    const url = new URL(window.location.href);
    url.searchParams.set("view", view);
    url.searchParams.delete("message");
    url.searchParams.delete("thread");
    url.searchParams.delete("tab");
    url.searchParams.delete("q");
    window.history.pushState(null, "", url);
  }
  function openActivity() {
    navigationGeneration.current++;
    setShowDms(false);
    setShowAgents(false);
    setShowFiles(false);
    setShowLater(false);
    setShowActivity(true);
    setShowDrafts(false);
    setPicking(false);
    setDirectory(false);
    setChannelDirectory(false);
    setDetails(undefined);
    setMessageTarget(null);
    setActivityKey((value) => value + 1);
    const url = new URL(window.location.href);
    url.searchParams.set("view", "activity");
    url.searchParams.delete("message");
    url.searchParams.delete("thread");
    url.searchParams.delete("tab");
    window.history.pushState(null, "", url);
  }
  const messageLocks = useRef(new Set<string>());
  const messageVersion = useRef(0);
  const messageVersions = useRef<Record<string, number>>({});
  const messageMutationsRef = useRef(messageMutations);
  messageMutationsRef.current = messageMutations;
  function resolveMessage(channel: string, message: Message): Message | null {
    if (message.deleted) return message;
    const key = reactionKey(channel, message.ts);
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
  async function changeMessage(
    channel: string,
    message: Message,
    text?: string,
    blocks: RichBlocks | null = null,
    removeForward = false,
  ): Promise<boolean> {
    if (message.deleted) return false;
    const key = reactionKey(channel, message.ts);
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
      setChannelNavigationEpoch((value) => value + 1);
      setChannelDirectory(false);
      setOutgoingTab(outgoingTabFromUrl());
      setSelected(selectedFromUrl());
      setMessageTarget(
        new URLSearchParams(window.location.search).get("message"),
      );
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
      setShowActivity(
        new URLSearchParams(window.location.search).get("view") === "activity",
      );
      setShowFiles(
        new URLSearchParams(window.location.search).get("view") === "files",
      );
      setShowLater(laterFromUrl() !== null);
      setLaterKind(laterFromUrl() ?? "todos");
      setShowDms(
        new URLSearchParams(window.location.search).get("view") === "dms",
      );
      setShowAgents(
        new URLSearchParams(window.location.search).get("view") === "agents",
      );
      setShowThreads(
        new URLSearchParams(window.location.search).get("view") === "threads",
      );
      setSearchQuery(searchFromUrl());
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
        if (
          selectedFromUrl() === null &&
          !new URLSearchParams(window.location.search).has("message")
        ) {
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

  function messageUnavailable() {
    const sentContext = Boolean(window.history.state?.sentContext);
    setFailedMessageEpoch(sentContext ? -1 : channelNavigationEpoch);
    setMessageTarget(null);
    const url = new URL(window.location.href);
    url.searchParams.delete("message");
    url.searchParams.delete("thread");
    window.history.replaceState(null, "", url);
    setDraftThread(undefined);
    if (!sentContext)
      setForwardLinkError({
        navigation: navigationGeneration.current,
        context: forwardContext.current,
        opener: null,
      });
  }
  useEffect(() => {
    if (messageTarget === null || (!workspace && !error)) return;
    setMessageReadError(-1);
    const abort = new AbortController();
    const navigation = navigationGeneration.current;
    const context = forwardContext.current;
    const valid =
      /^[0-9]+\.[0-9]{6}$/.test(messageTarget) &&
      Number.isFinite(
        new Date(Number(messageTarget.split(".")[0]) * 1000).getTime(),
      );
    const target = workspace?.channels.find(
      (item) => item.id === selected && item.is_member,
    );
    const key = reactionKey(selected ?? "", messageTarget);
    const originalPatch = messagePatches[key];
    const version = messageVersions.current[key] ?? 0;
    const wasLocked =
      messageLocks.current.has(key) ||
      Boolean(messageMutationsRef.current[key]?.unknown);
    async function check() {
      try {
        const thread = new URLSearchParams(window.location.search).get(
          "thread",
        );
        if (
          !valid ||
          !target ||
          (thread !== null &&
            (!/^[0-9]+\.[0-9]{6}$/.test(thread) ||
              !Number.isFinite(
                new Date(Number(thread.split(".")[0]) * 1000).getTime(),
              )))
        )
          throw new Error("unavailable");
        const root = await readForwardTarget(
          target.id,
          messageTarget!,
          thread,
          abort.signal,
        );
        if (
          !abort.signal.aborted &&
          navigation === navigationGeneration.current &&
          context === forwardContext.current
        ) {
          if (!wasLocked)
            setMessagePatches((old) => {
              if (
                abort.signal.aborted ||
                navigation !== navigationGeneration.current ||
                context !== forwardContext.current ||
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
                  : {
                      ...root,
                      forward_snapshot: root.forward_snapshot ?? null,
                    },
              };
            });
          setValidatedMessageEpoch(channelNavigationEpoch);
        }
      } catch (reason) {
        if (
          !abort.signal.aborted &&
          navigation === navigationGeneration.current &&
          context === forwardContext.current
        ) {
          if (
            reason instanceof UnconfirmedMessageTargetRead ||
            (window.history.state?.sentContext &&
              !(reason instanceof MissingMessageTarget))
          )
            setMessageReadError(channelNavigationEpoch);
          else messageUnavailable();
        }
      }
    }
    void check();
    return () => abort.abort();
  }, [
    messageTarget,
    workspace,
    error,
    selected,
    draftThread,
    channelNavigationEpoch,
    messageReadAttempt,
  ]);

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
  function navigateChannel(
    channel: Channel,
    thread?: string,
    message?: string,
    sentContext = false,
  ) {
    navigationGeneration.current++;
    setChannelNavigationEpoch((value) => value + 1);
    setFocusDraftComposer(false);
    setShowDrafts(false);
    setShowActivity(false);
    setShowLater(false);
    setShowFiles(false);
    setShowDms(false);
    setShowAgents(false);
    setDraftThread(thread);
    setMessageTarget(message ?? null);
    setPicking(false);
    setDirectory(false);
    setChannelDirectory(false);
    setDetails(undefined);
    const url = new URL(window.location.href);
    url.searchParams.set("channel", channel.id);
    url.searchParams.delete("view");
    url.searchParams.delete("q");
    url.searchParams.delete("tab");
    url.searchParams.delete("compose");
    clearSearchParams(url);
    if (thread) url.searchParams.set("thread", thread);
    else url.searchParams.delete("thread");
    if (message) url.searchParams.set("message", message);
    else url.searchParams.delete("message");
    window.history.pushState(
      sentContext ? { sentContext: true } : null,
      "",
      url,
    );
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
    const pendingFiles = picker ? [] : (attachmentsRef.current[key] ?? []);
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
    updateComposer(key, { pending: true, error: "" });
    try {
      const posted = picker
        ? await postMessage(channel, state.draft, threadTs)
        : await drafts.send(
            channel,
            state.draft,
            threadTs,
            state.blocks,
            ready.map((item) => item.file!.id),
          );
      if (ready.length) {
        const sent = new Set(ready.map((item) => item.localId));
        setAttachments((old) => ({
          ...old,
          [key]: (old[key] ?? []).filter((row) => !sent.has(row.localId)),
        }));
      }
      if (threadTs) {
        // Count the confirmed reply now; a delayed or failed follow-up read
        // must not leave a stale count (older follow-ups are invalidated).
        const version = ++messageVersion.current;
        const parentKey = reactionKey(channel, threadTs);
        setThreadParents((old) => {
          const parent = old[parentKey];
          if (!parent) return old;
          return {
            ...old,
            [parentKey]: {
              ...parent,
              reply_count: (parent.reply_count ?? 0) + 1,
            },
          };
        });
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
    setOutgoingTab("scheduled");
    setShowDrafts(true);
    setPicking(false);
    setDirectory(false);
    setChannelDirectory(false);
    const url = new URL(window.location.href);
    url.searchParams.set("view", "drafts");
    url.searchParams.set("tab", "scheduled");
    url.searchParams.delete("message");
    setMessageTarget(null);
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
      const result = await composeDrafts.consume(id, expected, operation);
      if (operation === "send") {
        const updated = await refreshWorkspace(
          new AbortController().signal,
        ).catch(() => null);
        if (
          navigation !== navigationGeneration.current ||
          id !== activeComposeId.current ||
          generation !== composeDrafts.get(id).generation
        )
          return;
        setEditOptions(false);
        const target =
          updated && "channel" in result && typeof result.channel === "string"
            ? updated.channels.find((channel) => channel.id === result.channel)
            : undefined;
        if (target) navigateChannel(target);
        else {
          setScheduleNotice(
            "Message sent, but the conversation could not be opened. Check Scheduled or reload to refresh conversations.",
          );
          showScheduled();
        }
      } else {
        setEditOptions(false);
        if (
          navigation === navigationGeneration.current &&
          id === activeComposeId.current &&
          generation === composeDrafts.get(id).generation
        )
          showScheduled();
        void refreshWorkspace(new AbortController().signal).catch(() => {});
      }
    } catch {
      if (
        navigation === navigationGeneration.current &&
        id === activeComposeId.current &&
        generation === composeDrafts.get(id).generation
      )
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
    // History/link navigation can reach a saved draft that is not listed.
    if (picking && !composeDrafts.loading && !composeDrafts.loadError)
      composeDrafts.ensure(composeId);
  }, [picking, composeId, composeDrafts.loading, composeDrafts.loadError]);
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
      url.searchParams.delete("message");
      setMessageTarget(null);
      url.searchParams.delete("view");
      url.searchParams.delete("q");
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
        [
          "groupName",
          "rename",
          "setTopic",
          "setPurpose",
          "archive",
          "unarchive",
          "invite",
          "join",
        ].includes(method) &&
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
        url.searchParams.delete("message");
        setMessageTarget(null);
        url.searchParams.delete("view");
        url.searchParams.delete("q");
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
      // B1 (CH2): a deleted channel is gone; move to #general like Slack.
      if (method === "delete" && navigation === navigationGeneration.current) {
        const next =
          updated.channels.find((c) => c.id === "C0000GEN") ??
          updated.channels.find((c) => c.is_member);
        if (next) navigateChannel(next);
        else setDetails(undefined);
      }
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
    url.searchParams.delete("message");
    setMessageTarget(null);
    url.searchParams.set("compose", id);
    url.searchParams.delete("thread");
    window.history.pushState(null, "", url);
  }
  function startCompose(users: string[] = []) {
    const id = crypto.randomUUID();
    composeDrafts.change(id, { users });
    openCompose(id);
  }
  function openSearch(query: string, params: Record<string, string> = {}) {
    navigationGeneration.current++;
    setShowDms(false);
    setShowAgents(false);
    setShowFiles(false);
    setShowActivity(false);
    setShowLater(false);
    setShowDrafts(false);
    setPicking(false);
    setDirectory(false);
    setChannelDirectory(false);
    setDetails(undefined);
    setMessageTarget(null);
    const url = new URL(window.location.href);
    url.searchParams.set("view", "search");
    url.searchParams.set("q", query);
    clearSearchParams(url);
    // B7: filters chosen in the Search dialog (chips) seed the results view.
    for (const [name, value] of Object.entries(params))
      url.searchParams.set(name, value);
    url.searchParams.delete("message");
    url.searchParams.delete("thread");
    url.searchParams.delete("tab");
    window.history.pushState(null, "", url);
    setSearchKey((value) => value + 1);
    setSearchQuery(query);
  }
  const searchActions: SearchActions = {
    onOpenMessage(match) {
      const target = workspace?.channels.find((c) => c.id === match.channel);
      if (target)
        navigateChannel(target, match.thread_ts ?? undefined, match.ts);
    },
    onOpenChannel(channel) {
      navigateChannel(channel);
    },
    onOpenPerson(id) {
      const dm = existingDm(id).find((item) => item.participantCount <= 1);
      if (dm) dm.open();
      else messagePerson(id);
    },
  };
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (
        (event.metaKey || event.ctrlKey) &&
        !event.shiftKey &&
        !event.altKey &&
        event.key.toLowerCase() === "k"
      ) {
        event.preventDefault();
        if (!switcher)
          switcherOpener.current = document.activeElement as HTMLElement | null;
        setSwitcher(true);
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [switcher]);
  function closeSwitcher(restoreFocus: boolean) {
    setSwitcher(false);
    const opener = switcherOpener.current;
    switcherOpener.current = null;
    if (restoreFocus && opener?.isConnected)
      setTimeout(() => opener.focus(), 0);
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
      .map((id) => personName(workspace?.users.find((u) => u.id === id)) ?? id)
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
          ...composerFiles(channel.id),
          sendDisabled: Boolean(drafts.get(channel.id).error),
          draft: drafts.get(channel.id).text,
          blocks: drafts.get(channel.id).blocks,
        }
      : emptyComposer;
  // Other navigations rewrite ?view=, so the URL decides whether results show.
  const searchView = searchQuery !== null && searchFromUrl() !== null;
  const threadsView =
    showThreads &&
    new URLSearchParams(window.location.search).get("view") === "threads";
  const conversationOpen = Boolean(
    !threadsView &&
    !searchView &&
    !showDrafts &&
    !channelDirectory &&
    !directory &&
    !picking &&
    !showActivity &&
    !showFiles &&
    !showLater &&
    !showDms &&
    !showAgents &&
    selectedChannel?.is_member,
  );
  // Exactly one rail item is current: the most specific open view, else Home
  // (channels, DMs, search, drafts and directories all live under Home).
  const railView: RailTabId = showActivity
    ? "activity"
    : showFiles
      ? "files"
      : showLater && laterKind === "todos"
        ? "later"
        : showDms
          ? "dms"
          : showAgents
            ? "agents"
            : "home";
  // Batch 1 (A1): exactly one sidebar item is current. It mirrors the main
  // pane's render order, so a nav view (Drafts & sent, Saved, Directories)
  // replaces the open conversation and other views highlight nothing.
  const sidebarCurrent: SidebarCurrent = threadsView
    ? { view: "threads" }
    : searchView || showFiles
      ? null
      : showLater
        ? laterKind === "saved"
          ? { view: "saved" }
          : null
        : showDms || showAgents || showActivity
          ? null
          : showDrafts
            ? { view: "drafts" }
            : channelDirectory
              ? null
              : directory
                ? { view: "directories" }
                : picking || !selected
                  ? null
                  : { conversation: selected };
  // Leaves every main-pane view before a sidebar view opens (Home stays current).
  function closeSidebarViews() {
    navigationGeneration.current++;
    setShowDms(false);
    setShowAgents(false);
    setShowFiles(false);
    setShowActivity(false);
    setShowLater(false);
    setShowDrafts(false);
    setPicking(false);
    setDirectory(false);
    setChannelDirectory(false);
    setDetails(undefined);
    setMessageTarget(null);
    const url = new URL(window.location.href);
    url.searchParams.delete("message");
    url.searchParams.delete("thread");
    url.searchParams.delete("tab");
    url.searchParams.delete("q");
    url.searchParams.delete("view");
    clearSearchParams(url);
    window.history.replaceState(window.history.state, "", url);
  }
  /** Parity batch 3 (F1): batch 1 wires the sidebar "Threads" item to this. */
  function openThreads() {
    closeSidebarViews();
    setShowThreads(true);
    setThreadsKey((value) => value + 1);
    const url = new URL(window.location.href);
    url.searchParams.set("view", "threads");
    window.history.pushState(null, "", url);
  }
  openThreadsRef.current = openThreads;
  function openChannelBrowser(create: boolean) {
    closeSidebarViews();
    setChannelDirectory(true);
    if (create) {
      setChannelName("");
      setPrivateChannel(false);
      if (!managementUnknown) setManagementError("");
      setCreateChannel(true);
    }
  }
  // B6 (CO2): composer "/" shortcut rows that open App-level views.
  const slashShortcut = useRef<(id: string) => void>(() => {});
  slashShortcut.current = (id) => {
    if (id === "browse" || id === "create") openChannelBrowser(id === "create");
    else if (id === "description" || id === "invite") {
      navigationGeneration.current++;
      setDetails(id === "invite" ? "members" : "about");
    }
  };
  useEffect(() => {
    const onShortcut = (event: Event) =>
      slashShortcut.current((event as CustomEvent<{ id: string }>).detail.id);
    window.addEventListener("chatter:shortcut", onShortcut);
    return () => window.removeEventListener("chatter:shortcut", onShortcut);
  }, []);
  /** Batch 8 (A6): a label for a history entry's URL, for the History menu. */
  function describeUrl(url: URL): string {
    const params = url.searchParams;
    const view = params.get("view");
    const views: Record<string, string> = {
      activity: "Activity",
      files: "Files",
      todos: "To-dos",
      later: "To-dos",
      saved: "Saved",
      threads: "Threads",
      drafts: "Drafts & sent",
      people: "Directories",
      dms: "DMs",
      agents: "Agents & tools",
      compose: "New message",
    };
    if (view === "search") return `Search: “${params.get("q") ?? ""}”`;
    if (view && views[view]) return views[view];
    const channel = workspace?.channels.find(
      (c) => c.id === params.get("channel"),
    );
    if (!channel) return view ? view[0].toUpperCase() + view.slice(1) : "Home";
    const name =
      channel.is_im || channel.is_mpim ? dmName(channel) : `#${channel.name}`;
    return params.get("thread") ? `Thread in ${name}` : name;
  }
  function openHome() {
    const home =
      workspace?.channels.find((c) => c.id === selected) ??
      workspace?.channels.find((c) => c.name === "general") ??
      workspace?.channels[0];
    if (home) navigateChannel(home);
  }
  // Parity2 B2 (KB1–KB4): global keyboard shortcuts (handlers in shortcuts.ts).
  function openRailTab(tab: RailTabId) {
    if (tab === "home") openHome();
    else if (tab === "dms" || tab === "agents") openRailView(tab);
    else if (tab === "activity") openActivity();
    else if (tab === "files") openFiles();
    else openLater("todos");
  }
  function setThreadPane(root: string | undefined) {
    setDraftThread(root);
    const url = new URL(window.location.href);
    url.searchParams.delete("message");
    if (root) url.searchParams.set("thread", root);
    else url.searchParams.delete("thread");
    window.history.replaceState(window.history.state, "", url);
  }
  const closedPane = useRef<{ channel: string; thread: string } | null>(null);
  useGlobalShortcuts({
    newMessage: () => startCompose(),
    browseChannels: () => openChannelBrowser(false),
    directory: () => {
      closeSidebarViews();
      setDirectory(true);
      const url = new URL(window.location.href);
      url.searchParams.set("view", "people");
      window.history.pushState(null, "", url);
    },
    setStatus: () => setIdentityModal("status"),
    toggleRightPane: () => {
      if (!conversationOpen || !selected) return;
      // The right pane is the thread; Details is a modal dialog here.
      if (draftThread) {
        closedPane.current = { channel: selected, thread: draftThread };
        setThreadPane(undefined);
      } else if (closedPane.current?.channel === selected) {
        setThreadPane(closedPane.current.thread);
        closedPane.current = null;
      }
    },
    railTab: (index) =>
      openRailTab(
        (["home", "dms", "activity", "files", "later", "agents"] as const)[
          index
        ],
      ),
    markCurrentRead: () => {
      if (conversationOpen && selected) void markRead(selected);
    },
    markAllRead: () => {
      const targets = (workspace?.channels ?? []).filter(
        (c) =>
          c.is_member && unreads[c.id]?.unread_count && unreads[c.id]?.latest,
      );
      void Promise.all(
        targets.map((c) =>
          markConversation(c.id, unreads[c.id]!.latest).catch(() => {}),
        ),
      ).then(() => poll());
    },
  });
  liveView.current = {
    selected,
    open: conversationOpen,
    thread: draftThread,
    epoch: channelNavigationEpoch,
    workspace,
  };
  useEffect(() => {
    void poll();
  }, [selected, channelNavigationEpoch, conversationOpen, workspace]);
  useEffect(() => {
    if (conversationOpen && selected && draftThread)
      void markThread(selected, draftThread)
        .then(() => poll())
        .catch(() => {});
  }, [selected, draftThread, conversationOpen]);
  return (
    <div className="workspace-shell">
      {switcher && workspace ? (
        <SearchDialog
          workspace={workspace}
          // The top-bar search reopens the current query; ⌘K starts empty.
          initial={
            searchView &&
            switcherOpener.current?.classList.contains("search-trigger")
              ? (searchQuery ?? "")
              : ""
          }
          context={conversationOpen ? selectedChannel : undefined}
          onSearch={(query, params) => {
            closeSwitcher(false);
            openSearch(query, params);
          }}
          onClose={() => closeSwitcher(true)}
          actions={{
            onOpenMessage: (m) => {
              closeSwitcher(false);
              searchActions.onOpenMessage(m);
            },
            onOpenChannel: (c) => {
              closeSwitcher(false);
              searchActions.onOpenChannel(c);
            },
            onOpenPerson: (id) => {
              closeSwitcher(false);
              searchActions.onOpenPerson(id);
            },
          }}
        />
      ) : null}
      <a className="skip-link" href="#channel-main">
        Skip to channel
      </a>
      <header className="topbar">
        <HistoryControls describe={describeUrl} />
        <SearchBox
          workspace={workspace}
          initial={searchView ? (searchQuery ?? "") : ""}
          onOpen={(opener) => {
            switcherOpener.current = opener;
            setSwitcher(true);
          }}
        />
        <HelpButton />
      </header>
      <Rail
        current={railView}
        activityUnread={activityUnread}
        onOpen={openRailTab}
        onNewMessage={() => startCompose()}
        onNewChannel={() => openChannelBrowser(true)}
      >
        <SelfMenu
          team={workspace?.team}
          me={currentUser}
          now={workspace?.worldTime ?? 0}
          onOpen={setIdentityModal}
          onChanged={identityChanged}
        />
      </Rail>
      <SidebarResizer />
      <Sidebar
        workspace={workspace}
        error={error}
        unreads={unreads}
        selected={selected}
        current={sidebarCurrent}
        draftCount={draftCount}
        dmName={dmName}
        onCompose={() => startCompose()}
        onOpenSwitcher={(opener) => {
          switcherOpener.current = opener;
          setSwitcher(true);
        }}
        onDrafts={() => {
          closeSidebarViews();
          setOutgoingTab("drafts");
          setShowDrafts(true);
          const url = new URL(window.location.href);
          url.searchParams.set("view", "drafts");
          url.searchParams.set("tab", "drafts");
          window.history.pushState(null, "", url);
        }}
        onDirectories={() => {
          closeSidebarViews();
          setDirectory(true);
          const url = new URL(window.location.href);
          url.searchParams.set("view", "people");
          window.history.pushState(null, "", url);
        }}
        onThreads={openThreads}
        onSaved={() => openLater("saved")}
        onBrowseChannels={() => openChannelBrowser(false)}
        onCreateChannel={() => openChannelBrowser(true)}
        onNavigate={navigate}
        onDetails={(target) => {
          if (!conversationOpen || selected !== target.id)
            navigateChannel(target);
          setDetails("about");
        }}
        onLeave={(target) => void manage("leave", { channel: target.id })}
        onEditDefaults={() => setIdentityModal("preferences")}
        onReadChanged={() => void poll()}
      />
      <main id="channel-main" className="channel-main">
        {messageTarget !== null &&
        messageReadError === channelNavigationEpoch ? (
          <div className="message-target-read-error">
            <span role="alert">
              Could not open this message. Your requested conversation and
              message are retained.
            </span>
            <button onClick={() => setMessageReadAttempt((value) => value + 1)}>
              Retry
            </button>
          </div>
        ) : null}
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
        ) : searchView ? (
          <SearchResults
            key={`${searchKey}:${searchQuery ?? ""}`}
            workspace={workspace}
            query={searchQuery ?? ""}
            actions={searchActions}
            onOpenFile={(file) => {
              const share = file.shares[0];
              const target = workspace.channels.find(
                (c) => c.id === share?.channel,
              );
              if (share && target)
                navigateChannel(target, share.thread_ts, share.ts);
            }}
          />
        ) : threadsView ? (
          <ThreadsView
            key={threadsKey}
            workspace={workspace}
            onOpenThread={(target, thread, message) =>
              navigateChannel(target, thread, message)
            }
            onOpenChannel={(target) => navigateChannel(target)}
          />
        ) : showFiles ? (
          <FilesView
            key={filesKey}
            workspace={workspace}
            onOpen={(file) => {
              const share = file.shares[0];
              const target = workspace.channels.find(
                (c) => c.id === share?.channel,
              );
              if (share && target)
                navigateChannel(target, share.thread_ts, share.ts);
            }}
          />
        ) : showLater && laterKind === "saved" ? (
          <SavedView
            key={laterKey}
            workspace={workspace}
            onOpen={(channelId, thread, ts) => {
              const target = workspace.channels.find((c) => c.id === channelId);
              if (target) navigateChannel(target, thread, ts);
            }}
          />
        ) : showLater ? (
          <TodosView
            key={laterKey}
            workspace={workspace}
            onOpen={(channelId, thread, ts) => {
              const target = workspace.channels.find((c) => c.id === channelId);
              if (target) navigateChannel(target, thread, ts);
            }}
          />
        ) : showDms ? (
          <DirectMessages
            workspace={workspace}
            unreads={unreads}
            dmName={dmName}
            onOpen={(channel) => navigateChannel(channel)}
            onNew={() => startCompose()}
          />
        ) : showAgents ? (
          <AgentsAndTools />
        ) : showActivity ? (
          <Activity
            workspace={workspace}
            refreshKey={activityKey}
            onOpen={(item) => {
              const target = workspace.channels.find(
                (c) => c.id === item.channel,
              );
              if (target)
                navigateChannel(target, item.thread_ts ?? undefined, item.ts);
            }}
          />
        ) : showDrafts ? (
          <Drafts
            drafts={drafts}
            composeDrafts={composeDrafts}
            workspace={workspace}
            onOpen={(channel, thread) => {
              navigateChannel(channel, thread);
              // A thread draft focuses the thread composer instead.
              setFocusDraftComposer(!thread);
            }}
            onOpenCompose={openCompose}
            scheduled={scheduled}
            tab={outgoingTab}
            onTabChange={(tab) => {
              navigationGeneration.current++;
              setOutgoingTab(tab);
              const url = new URL(window.location.href);
              url.searchParams.set("tab", tab);
              window.history.pushState(null, "", url);
            }}
            onOpenSent={(channel, thread, message) =>
              navigateChannel(channel, thread, message, true)
            }
            onMissingChannels={(signal) => {
              const navigation = navigationGeneration.current;
              const generation = ++workspaceGeneration.current;
              void loadWorkspace(signal)
                .then((value) => {
                  const params = new URLSearchParams(window.location.search);
                  if (
                    !signal.aborted &&
                    appMounted.current &&
                    navigation === navigationGeneration.current &&
                    generation === workspaceGeneration.current &&
                    params.get("view") === "drafts" &&
                    params.get("tab") === "sent"
                  )
                    setWorkspace(value);
                })
                .catch(() => {});
            }}
            onEditScheduled={editQueued}
            onSendScheduled={async (item) => {
              const navigation = navigationGeneration.current;
              const result = await sendScheduled(item.id, item.revision);
              void refreshWorkspace(new AbortController().signal)
                .catch(() => null)
                .then((updated) => {
                  if (
                    !appMounted.current ||
                    navigation !== navigationGeneration.current
                  )
                    return;
                  const target = updated?.channels.find(
                    (channel) => channel.id === result.channel,
                  );
                  if (target) navigateChannel(target);
                  else {
                    setScheduleNotice(
                      "Message sent, but the conversation could not be opened. Check Scheduled or reload to refresh conversations.",
                    );
                    showScheduled();
                  }
                });
            }}
            onCancelScheduled={async (item) => {
              await composeDrafts.cancelRow(item.id, item.revision);
            }}
          />
        ) : channelDirectory ? (
          <div className="people-view">
            <header>
              <h1>Directories</h1>
              <DirectoryTabs />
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
                Create Channel
              </button>
            </div>
            {createChannel ? (
              <CreateChannel
                team={workspace.team}
                taken={workspace.channels
                  .filter((c) => !c.is_im && !c.is_mpim)
                  .map((c) => c.name)}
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
                  }).then((ok) => {
                    const id = new URLSearchParams(window.location.search).get(
                      "channel",
                    );
                    if (ok && id) setAddPeopleTo({ id, afterCreate: true });
                  })
                }
              />
            ) : null}
            <ChannelBrowser
              channels={workspace.channels}
              search={channelSearch}
              onOpen={(e, c) => {
                setChannelDirectory(false);
                navigate(e, c);
              }}
              onManage={manage}
            />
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
            refreshKey={identityVersion}
            onEditProfile={(section) => setIdentityModal(profileModal(section))}
            onChannels={() => {
              navigationGeneration.current++;
              setMessageTarget(null);
              const url = new URL(window.location.href);
              url.searchParams.delete("message");
              url.searchParams.delete("view");
              window.history.pushState(null, "", url);
              setDirectory(false);
              setChannelDirectory(true);
            }}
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
                    dmPending ||
                    dmUnknown ||
                    Boolean(
                      composeDraft.scheduled_id &&
                      (!editingScheduled ||
                        (editingScheduled.destination_available !== false &&
                          editingScheduled.status !== "failed")),
                    )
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
                key={picking ? `compose:${composeId}` : channel.id}
                onEditProfile={() => setIdentityModal("profile")}
                initialThread={picking ? undefined : draftThread}
                messageNavigationPending={
                  !picking &&
                  ((messageTarget !== null &&
                    validatedMessageEpoch !== channelNavigationEpoch) ||
                    failedMessageEpoch === channelNavigationEpoch)
                }
                messageTarget={
                  validatedMessageEpoch === channelNavigationEpoch
                    ? messageTarget
                    : null
                }
                onMessageUnavailable={messageUnavailable}
                embedded={picking}
                focusComposer={!picking && focusDraftComposer}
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
                onChangeMessage={(message, text, blocks, removeForward) =>
                  changeMessage(
                    channel.id,
                    message,
                    text,
                    blocks,
                    removeForward,
                  )
                }
                forwardRows={forwardRows[channel.id] ?? noForwardRows}
                onForwardRowsApplied={(rows) =>
                  setForwardRows((old) =>
                    old[channel.id] === rows
                      ? { ...old, [channel.id]: noForwardRows }
                      : old,
                  )
                }
                onForwardSource={(snapshot, opener) =>
                  void openForwardSource(snapshot, opener)
                }
                onThreadContextChange={(root) => {
                  forwardContext.current++;
                  if (picking) return;
                  setFailedMessageEpoch(-1);
                  setMessageTarget(null);
                  setDraftThread(root);
                  const url = new URL(window.location.href);
                  url.searchParams.delete("message");
                  if (root) url.searchParams.set("thread", root);
                  else url.searchParams.delete("thread");
                  window.history.replaceState(null, "", url);
                }}
                navigationEpoch={channelNavigationEpoch}
                onForward={(message, opener) => {
                  const author = workspace.users.find(
                    (user) => user.id === message.user,
                  );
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
                      message.forward_snapshot &&
                      !message.text &&
                      !message.blocks?.length
                        ? message.forward_snapshot
                        : {
                            channel: channel.id,
                            ts: message.ts,
                            thread_ts:
                              message.thread_ts &&
                              message.thread_ts !== message.ts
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
                            label: channel.is_im
                              ? "Direct Message"
                              : channel.name,
                            permalink: "",
                            is_private: channel.is_private && !channel.is_im,
                            origin_deleted: false,
                          },
                  });
                }}
                onMessageChannel={(id, ts) => {
                  const target = workspace.channels.find(
                    (item) => item.id === id,
                  );
                  if (target && (!ts || target.is_member))
                    navigateChannel(target, ts);
                }}
                onOpenMessage={(thread, ts) =>
                  navigateChannel(channel, thread, ts)
                }
                messageEpoch={messageEpoch}
                metadataEpoch={metadataEpoch[channel.id] ?? 0}
                unreadBoundary={
                  !picking && unreadBoundary?.channel === channel.id
                    ? unreadBoundary.lastRead
                    : null
                }
                onMarkUnread={
                  !picking && channel.is_member
                    ? (message) => void markUnread(channel.id, message)
                    : undefined
                }
                onMarkRead={
                  !picking && channel.is_member
                    ? () => void markRead(channel.id)
                    : undefined
                }
                onMessagePerson={messagePerson}
                existingDm={existingDm}
                onDetails={(members) => {
                  navigationGeneration.current++;
                  setDetails(members ? "members" : "about");
                }}
                onDetailsTab={(tab) => {
                  navigationGeneration.current++;
                  setDetails(tab);
                }}
                onManage={manage}
                notificationDefault={workspace.preferences.notifications}
                reactionControls={(message) =>
                  reactionControls(channel, message)
                }
                reactionReadEpoch={() => reactionEpoch.current}
                onReactionRead={(messages, epoch) =>
                  observeReactions(channel.id, messages, epoch)
                }
                composer={{
                  ...composer,
                  messageLink: picking ? composeDraft.message_link : null,
                  onRemoveLinkPreview:
                    picking && composeDraft.message_link
                      ? () =>
                          composeDrafts.change(composeId, {
                            message_link: {
                              ...composeDraft.message_link!,
                              preview: null,
                              preview_enabled: false,
                            },
                          })
                      : undefined,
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
                          key={composeId}
                          ref={editOptionsTrigger}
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
                              onClick={() => {
                                setEditOptions(false);
                                setSendConfirmation({
                                  id: composeId,
                                  scheduledId: composeDraft.scheduled_id!,
                                  navigation: navigationGeneration.current,
                                  destination: channel.name,
                                  opener: editOptionsTrigger.current,
                                });
                              }}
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
                  ...composerFiles(JSON.stringify([channel.id, ts])),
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
                      messageLink={composeDraft.message_link}
                      onRemoveLinkPreview={
                        composeDraft.message_link
                          ? () =>
                              composeDrafts.change(composeId, {
                                message_link: {
                                  ...composeDraft.message_link!,
                                  preview: null,
                                  preview_enabled: false,
                                },
                              })
                          : undefined
                      }
                      users={workspace.users}
                      channels={workspace.channels}
                      onChange={(text, blocks) =>
                        composeDrafts.change(composeId, { text, blocks })
                      }
                      actions={
                        composeDraft.scheduled_id ? (
                          <>
                            <button
                              type="button"
                              className="schedule-primary"
                              disabled
                            >
                              Save changes
                            </button>
                            <div className="edit-schedule-options">
                              <button type="button" disabled>
                                Message options
                              </button>
                            </div>
                          </>
                        ) : undefined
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
      {sendConfirmation &&
      picking &&
      sendConfirmation.id === composeId &&
      sendConfirmation.scheduledId === composeDraft.scheduled_id &&
      sendConfirmation.navigation === navigationGeneration.current ? (
        <SendConfirmation
          destination={sendConfirmation.destination}
          busy={dmPending}
          blocked={dmUnknown || Boolean(dmError || composeEntry.error)}
          onClose={() => setSendConfirmation(undefined)}
          onRestoreFocus={() => {
            const opener = sendConfirmation.opener;
            if (
              opener?.isConnected &&
              opener === editOptionsTrigger.current &&
              sendConfirmation.id === activeComposeId.current &&
              sendConfirmation.navigation === navigationGeneration.current
            )
              opener.focus();
          }}
          onSend={() => {
            if (
              sendConfirmation.id === activeComposeId.current &&
              sendConfirmation.navigation === navigationGeneration.current &&
              !dmPending &&
              !dmUnknown &&
              !dmError &&
              !composeEntry.error
            )
              void editScheduledAction("send");
          }}
        />
      ) : null}
      {forward &&
      workspace &&
      forward.navigation === navigationGeneration.current &&
      forward.context === forwardContext.current ? (
        <Forwarding
          snapshot={forward.snapshot}
          sourceChannel={forward.sourceChannel}
          sourceTs={forward.sourceTs}
          sourceThreadTs={forward.sourceThreadTs}
          sourceKind={forward.sourceKind}
          sourcePrivate={forward.sourcePrivate}
          users={workspace.users}
          channels={workspace.channels}
          currentUserId={workspace.userId}
          unknown={Boolean(
            forwardUnknown[
              JSON.stringify([forward.sourceChannel, forward.sourceTs])
            ],
          )}
          unknownDestination={
            forwardUnknown[
              JSON.stringify([forward.sourceChannel, forward.sourceTs])
            ]?.destination
          }
          initialText={
            forwardUnknown[
              JSON.stringify([forward.sourceChannel, forward.sourceTs])
            ]?.text
          }
          initialBlocks={
            forwardUnknown[
              JSON.stringify([forward.sourceChannel, forward.sourceTs])
            ]?.blocks
          }
          unknownScheduledId={
            forwardUnknown[
              JSON.stringify([forward.sourceChannel, forward.sourceTs])
            ]?.schedule?.id
          }
          clock={scheduled.data}
          onSchedule={async (destination, text, blocks, when, id) => {
            const key = JSON.stringify([
              forward.sourceChannel,
              forward.sourceTs,
            ]);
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
              if (
                appMounted.current &&
                forward.navigation === navigationGeneration.current &&
                forward.context === forwardContext.current
              ) {
                forwardFocus.current = {
                  opener: forward.opener,
                  navigation: forward.navigation,
                  context: forward.context,
                };
                setForward(undefined);
                setScheduleNotice("Message scheduled.");
              }
              void scheduled.refresh().catch(() => {
                if (appMounted.current)
                  setScheduleNotice(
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
          }}
          onClose={() => {
            forwardFocus.current = {
              opener: forward.opener,
              navigation: forward.navigation,
              context: forward.context,
            };
            setForward(undefined);
          }}
          onCheck={async (id) => {
            try {
              const key = JSON.stringify([
                forward.sourceChannel,
                forward.sourceTs,
              ]);
              const uncertain = forwardUnknown[key];
              if (uncertain?.schedule) {
                const data = await scheduled.refresh();
                const item = data.messages.find(
                  (row) => row.id === uncertain.schedule?.id,
                );
                if (!item || !matchesForwardSchedule(item, uncertain.schedule))
                  return "Scheduled creation is still unconfirmed or changed. Your comment is kept; no retry was made.";
                if (
                  appMounted.current &&
                  forward.navigation === navigationGeneration.current &&
                  forward.context === forwardContext.current
                ) {
                  setForwardUnknown((old) => {
                    const next = { ...old };
                    delete next[key];
                    return next;
                  });
                  forwardFocus.current = {
                    opener: forward.opener,
                    navigation: forward.navigation,
                    context: forward.context,
                  };
                  setForward(undefined);
                  setScheduleNotice(
                    "Forward found in Scheduled. Review its delivery status there.",
                  );
                }
                return null;
              }
              const result = await loadHistory(id);
              if (
                !appMounted.current ||
                forward.navigation !== navigationGeneration.current ||
                forward.context !== forwardContext.current
              )
                return null;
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
          }}
          onSend={async (destination, text, blocks) => {
            const key = JSON.stringify([
              forward.sourceChannel,
              forward.sourceTs,
            ]);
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
              if (
                appMounted.current &&
                forward.navigation === navigationGeneration.current &&
                forward.context === forwardContext.current
              ) {
                rememberForwardRows(result.channel, [result.posted]);
                forwardFocus.current = {
                  opener: forward.opener,
                  navigation: forward.navigation,
                  context: forward.context,
                };
                setForward(undefined);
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
          }}
        />
      ) : null}
      {forwardLinkError &&
      forwardLinkError.navigation === navigationGeneration.current &&
      forwardLinkError.context === forwardContext.current ? (
        <ForwardLinkUnavailable
          onClose={() => setForwardLinkError(undefined)}
          onRetry={
            forwardLinkError.retry
              ? () => {
                  const { retry, opener } = forwardLinkError;
                  if (!retry || !opener) return;
                  setForwardLinkError(undefined);
                  void openForwardSource(retry, opener);
                }
              : undefined
          }
          onRestoreFocus={() => {
            if (
              forwardLinkError.opener?.isConnected &&
              forwardLinkError.navigation === navigationGeneration.current &&
              forwardLinkError.context === forwardContext.current
            )
              forwardLinkError.opener.focus();
          }}
        />
      ) : null}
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
      {addPeopleTo &&
      workspace &&
      workspace.channels.some((c) => c.id === addPeopleTo.id) ? (
        <InvitePeople
          key={addPeopleTo.id}
          channel={workspace.channels.find((c) => c.id === addPeopleTo.id)!}
          afterCreate={addPeopleTo.afterCreate}
          loadMembers
          team={workspace.team}
          isAdmin={workspace.users.some(
            (u) => u.id === workspace.userId && (u.is_admin || u.is_owner),
          )}
          canReplace={false}
          users={workspace.users.filter(
            (user) =>
              !user.deleted &&
              user.id !== workspace.userId &&
              !(
                workspace.channels.find((c) => c.id === addPeopleTo.id)
                  ?.members ?? []
              ).includes(user.id),
          )}
          busy={managementPending}
          error={managementError}
          unknown={managementUnknown}
          onCancel={() => setAddPeopleTo(undefined)}
          onInvite={(ids) =>
            void manage("invite", {
              channel: addPeopleTo.id,
              users: ids.join(","),
            }).then((ok) => ok && setAddPeopleTo(undefined))
          }
          onReplace={() => undefined}
        />
      ) : null}
      {details && channel && workspace ? (
        <Details
          key={channel.id}
          channel={channel}
          users={workspace.users}
          currentUserId={workspace.userId}
          worldTime={workspace.worldTime}
          initialMembers={details === "members"}
          initialTab={details}
          notificationDefault={workspace.preferences.notifications}
          onClose={() => setDetails(undefined)}
          onMessage={messagePerson}
          existingDm={existingDm}
          onManage={manage}
          managementError={managementError}
          managementUnknown={managementUnknown}
        />
      ) : null}
      <IdentityLayer
        modal={identityModal}
        setModal={setIdentityModal}
        me={currentUser}
        worldTime={workspace?.worldTime ?? 0}
        preferences={workspace?.preferences}
        refreshKey={identityVersion}
        existingDm={existingDm}
        onMessage={messagePerson}
        onChanged={identityChanged}
        onPreferences={(preferences) =>
          setWorkspace((old) => (old ? { ...old, preferences } : old))
        }
        team={workspace?.team}
      />
    </div>
  );
}

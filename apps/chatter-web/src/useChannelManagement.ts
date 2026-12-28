import { useRef, useState, type RefObject } from "react";
import {
  ApiRejection,
  manageChannel,
  replacePrivateChannel,
  setGroupName as saveGroupName,
  type Channel,
  type Workspace,
} from "./api";

/** Owns changes to channels (create, rename, join, archive…) and the Create channel form. */
export function useChannelManagement({
  navigationGeneration,
  refreshWorkspace,
  onConversationChanged,
  onCreated,
  onReplaced,
  closeDetails,
  navigateChannel,
}: {
  /** Counts navigations: a late answer must not move someone who has left. */
  navigationGeneration: RefObject<number>;
  refreshWorkspace(signal: AbortSignal): Promise<Workspace>;
  onConversationChanged(channel: string): void;
  onCreated(channel: string): void;
  /** A private channel was replaced by a new one with other members. */
  onReplaced(channel: string): void;
  closeDetails(): void;
  navigateChannel(channel: Channel): void;
}) {
  const [createChannel, setCreateChannel] = useState(false);
  const [channelName, setChannelName] = useState("");
  const [privateChannel, setPrivateChannel] = useState(false);
  const [managementError, setManagementError] = useState("");
  const [managementPending, setManagementPending] = useState(false);
  const [managementUnknown, setManagementUnknown] = useState(false);
  const managementLock = useRef(false);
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
        onConversationChanged(args.channel);
      const updated = await refreshWorkspace(new AbortController().signal);
      if (
        (method === "create" || method === "replacePrivate") &&
        id &&
        navigation === navigationGeneration.current
      ) {
        if (method === "create") onCreated(id);
        else onReplaced(id);
        setCreateChannel(false);
        setChannelName((current) => (current === args.name ? "" : current));
      }
      if (
        method === "leave" &&
        navigation === navigationGeneration.current &&
        !updated.channels.some((c) => c.id === args.channel)
      )
        closeDetails();
      // A deleted channel is gone; move to #general like Slack.
      if (method === "delete" && navigation === navigationGeneration.current) {
        const next =
          updated.channels.find((c) => c.id === "C0000GEN") ??
          updated.channels.find((c) => c.is_member);
        if (next) navigateChannel(next);
        else closeDetails();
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
  function showCreateForm() {
    setChannelName("");
    setPrivateChannel(false);
    if (!managementUnknown) setManagementError("");
    setCreateChannel(true);
  }
  return {
    manage,
    pending: managementPending,
    error: managementError,
    /** The last change may or may not be saved; only a reload can tell. */
    unknown: managementUnknown,
    dismissError: () => setManagementError(""),
    createForm: {
      open: createChannel,
      name: channelName,
      setName: setChannelName,
      isPrivate: privateChannel,
      setPrivate: setPrivateChannel,
      show: showCreateForm,
      close: () => setCreateChannel(false),
    },
  };
}

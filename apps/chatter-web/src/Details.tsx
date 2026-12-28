import { useEffect, useRef, useState, type ReactNode } from "react";
import { formatDateTime } from "./identity-display";
import {
  loadDetails,
  loadProfile,
  openDm,
  type BootstrapUser,
  type Channel,
  type User,
} from "./api";
import { InvitePeople } from "./InvitePeople";
import { Profile, type ExistingDm } from "./Profile";
import { Icon, Unavailable } from "./icons";
import {
  NotificationsMenu,
  StarToggle,
  copyText,
  useChannelPrefs,
} from "./ChannelPrefs";
import type { ChannelNotificationLevel } from "./api";

type Props = {
  channel: Channel;
  users: BootstrapUser[];
  currentUserId: string;
  worldTime: number;
  initialMembers: boolean;
  onClose(): void;
  onMessage(user: string): void;
  existingDm: ExistingDm;
  onManage(method: string, args: Record<string, unknown>): Promise<boolean>;
  managementError: string;
  managementUnknown: boolean;
  /** Batch 4: open on this tab (overrides initialMembers). */
  initialTab?: "about" | "members" | "settings" | "tabs";
  notificationDefault?: ChannelNotificationLevel;
};
export function Details({
  channel,
  users,
  currentUserId,
  worldTime,
  initialMembers,
  onClose,
  onMessage,
  existingDm,
  onManage,
  managementError,
  managementUnknown,
  initialTab,
  notificationDefault = "mentions",
}: Props) {
  const prefs = useChannelPrefs(channel.id);
  const [copied, setCopied] = useState("");
  const dialog = useRef<HTMLDialogElement>(null);
  const confirmation = useRef<HTMLDialogElement>(null);
  const archiveButton = useRef<HTMLButtonElement>(null);
  const editDialog = useRef<HTMLDialogElement>(null);
  const editButton = useRef<HTMLButtonElement | null>(null);
  function cancelArchive() {
    confirmation.current?.close();
    setConfirmArchive(false);
    archiveButton.current?.focus();
  }
  const [confirmArchive, setConfirmArchive] = useState(false);
  // B1 (CH2, CH3): "Delete channel?" / "Change to a private channel?" dialogs.
  const [danger, setDanger] = useState<"delete" | "private">();
  const [deleteChecked, setDeleteChecked] = useState(false);
  const [tab, setTab] = useState<
    "about" | "members" | "apps" | "tabs" | "settings"
  >(initialTab ?? (initialMembers ? "members" : "about"));
  const [details, setDetails] = useState<{
    created: number;
    creator: string;
    members: string[];
  }>();
  const [profileId, setProfileId] = useState<string>();
  const memberButton = useRef<HTMLButtonElement | null>(null);
  const restoreMemberFocus = useRef(false);
  function closeProfile() {
    restoreMemberFocus.current = true;
    setProfileId(undefined);
    setError("");
  }
  useEffect(() => {
    if (!profileId && restoreMemberFocus.current) {
      memberButton.current?.focus();
      restoreMemberFocus.current = false;
    }
  }, [profileId]);
  const [profile, setProfile] = useState<User>();
  const [search, setSearch] = useState("");
  const [editing, setEditing] = useState<"name" | "topic" | "purpose">();
  const [value, setValue] = useState("");
  const [expectedName, setExpectedName] = useState("");
  const [inviting, setInviting] = useState(false);
  const inviteButton = useRef<HTMLButtonElement>(null);
  const [busy, setBusy] = useState(false);
  const isChannel = !channel.is_im && !channel.is_mpim;
  const tabs =
    isChannel || channel.is_mpim
      ? (["about", "members", "apps", "tabs", "settings"] as const)
      : (["about", "tabs"] as const);
  // B1 (CH6/CH7): 1:1 DM About shows the other person; "Add people to this
  // conversation" opens a new group DM.
  const imOther = channel.is_im
    ? ((channel.members ?? []).find((id) => id !== currentUserId) ??
      currentUserId)
    : undefined;
  const [imUser, setImUser] = useState<User>();
  const [addingToDm, setAddingToDm] = useState(false);
  useEffect(() => {
    if (!imOther) return;
    const controller = new AbortController();
    loadProfile(imOther, controller.signal).then(setImUser, () => {});
    return () => controller.abort();
  }, [imOther]);
  const splitsApps = (tabs as readonly string[]).includes("apps");
  const usersById = new Map(users.map((user) => [user.id, user]));
  const matchingMembers =
    details?.members.filter((id) => {
      const user = usersById.get(id);
      if (
        splitsApps &&
        (tab === "members" || tab === "apps") &&
        Boolean(user?.is_bot) !== (tab === "apps")
      )
        return false;
      return `${user?.real_name ?? id} ${user?.name ?? ""}`
        .toLowerCase()
        .includes(search.toLowerCase());
    }) ?? [];
  async function manage(method: string, args: Record<string, unknown> = {}) {
    setBusy(true);
    try {
      const ok = await onManage(method, { channel: channel.id, ...args });
      if (ok) {
        setConfirmArchive(false);
        setEditing(undefined);
        setInviting(false);
        setAttempt((n) => n + 1);
      }
      return ok;
    } finally {
      setBusy(false);
    }
  }
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  useEffect(() => {
    if (confirmArchive) confirmation.current?.showModal();
  }, [confirmArchive]);
  useEffect(() => {
    if (editing) {
      editDialog.current?.showModal();
      editDialog.current?.querySelector("input")?.focus();
    }
  }, [editing]);
  function cancelEdit() {
    editDialog.current?.close();
    setEditing(undefined);
    editButton.current?.focus();
  }
  useEffect(() => {
    const controller = new AbortController();
    setError("");
    loadDetails(channel.id, controller.signal)
      .then(setDetails)
      .catch((reason: unknown) => {
        if (!controller.signal.aborted)
          setError(
            reason instanceof Error ? reason.message : "Details unavailable.",
          );
      });
    return () => controller.abort();
  }, [channel.id, attempt]);
  useEffect(() => {
    if (!profileId) return;
    const controller = new AbortController();
    setProfile(undefined);
    loadProfile(profileId, controller.signal)
      .then(setProfile)
      .catch((reason: unknown) => {
        if (!controller.signal.aborted)
          setError(
            reason instanceof Error ? reason.message : "Profile unavailable.",
          );
      });
    return () => controller.abort();
  }, [profileId, attempt]);
  return (
    <dialog
      ref={dialog}
      className="details-dialog"
      onCancel={(event) => {
        event.preventDefault();
        if (profileId) closeProfile();
        else onClose();
      }}
      aria-labelledby="details-title"
    >
      <header>
        <h2 id="details-title">
          {channel.is_mpim ? <Icon name="people" /> : channel.is_im ? "" : "# "}
          {channel.name}
        </h2>
        <button aria-label="Close details" onClick={onClose}>
          ×
        </button>
      </header>
      <div className="details-group-actions">
        <StarToggle channel={channel} control={prefs} />
        <NotificationsMenu
          channel={channel}
          control={prefs}
          fallback={notificationDefault}
          variant="dropdown"
        />
        <Unavailable name="Huddle">
          <Icon name="headphones" /> Huddle
        </Unavailable>
      </div>
      <div
        className="details-tabs"
        role="tablist"
        aria-label="Conversation details"
      >
        {tabs.map((item, index) => (
          <button
            key={item}
            id={`details-tab-${item}`}
            role="tab"
            aria-selected={tab === item}
            aria-controls={`details-panel-${item}`}
            tabIndex={tab === item ? 0 : -1}
            onClick={() => {
              setTab(item);
              setProfileId(undefined);
            }}
            onKeyDown={(event) => {
              const next =
                event.key === "ArrowRight"
                  ? (index + 1) % tabs.length
                  : event.key === "ArrowLeft"
                    ? (index - 1 + tabs.length) % tabs.length
                    : event.key === "Home"
                      ? 0
                      : event.key === "End"
                        ? tabs.length - 1
                        : -1;
              if (next < 0) return;
              event.preventDefault();
              setTab(tabs[next]);
              setProfileId(undefined);
              document.getElementById(`details-tab-${tabs[next]}`)?.focus();
            }}
          >
            {item === "about"
              ? "About"
              : item === "members"
                ? `Members ${details ? details.members.filter((id) => !splitsApps || !usersById.get(id)?.is_bot).length : ""}`
                : item === "apps"
                  ? `Agents & apps ${details ? details.members.filter((id) => usersById.get(id)?.is_bot).length : ""}`
                  : item === "tabs"
                    ? "Tabs"
                    : "Settings"}
          </button>
        ))}
        {splitsApps ? (
          <Unavailable name="Automations">Automations</Unavailable>
        ) : null}
      </div>
      <div
        role="tabpanel"
        id={`details-panel-${tab}`}
        aria-labelledby={`details-tab-${tab}`}
        tabIndex={0}
      >
        {managementError ? (
          <p role="alert">
            {managementError}{" "}
            {managementUnknown ? (
              <button onClick={() => window.location.reload()}>Reload</button>
            ) : null}
          </p>
        ) : null}
        {error ? (
          <div role="alert">
            {error}{" "}
            <button
              onClick={() => {
                setAttempt((n) => n + 1);
              }}
            >
              Retry
            </button>
          </div>
        ) : !details ? (
          <p role="status">Loading details…</p>
        ) : profileId ? (
          !profile ? (
            <p role="status">Loading profile…</p>
          ) : (
            <div
              onKeyDown={(event) => {
                if (event.key === "Escape") {
                  event.stopPropagation();
                  event.preventDefault();
                  closeProfile();
                }
              }}
            >
              <button autoFocus onClick={closeProfile}>
                ←{" "}
                {tab === "apps"
                  ? "Agents & apps"
                  : tab === "about"
                    ? "About"
                    : "Members"}
              </button>
              <Profile
                user={profile}
                currentUserId={currentUserId}
                worldTime={worldTime}
                onMessage={onMessage}
                existingDm={existingDm}
              />
            </div>
          )
        ) : tab === "tabs" ? (
          <div className="details-content">
            <p>
              Tabs appear at the top of the{" "}
              {isChannel ? "channel" : "conversation"}, for everyone in it.
            </p>
            <ul className="details-tab-list" aria-label="Tabs">
              <li>
                <Icon name="chat" /> Messages
                <Unavailable name="Hide Messages tab">Hide</Unavailable>
                <Unavailable name="Move Messages tab">Move</Unavailable>
              </li>
            </ul>
            <Unavailable name="Add a tab">
              <Icon name="plus" /> Add a tab
            </Unavailable>
          </div>
        ) : tab === "about" || tab === "settings" ? (
          <div className="details-content">
            {isChannel ? (
              <div className="details-group">
                {(
                  [
                    ["name", "Channel name", channel.name],
                    ["topic", "Topic", channel.topic?.value ?? ""],
                    ["purpose", "Description", channel.purpose?.value ?? ""],
                  ] as const
                )
                  .filter(([key]) => tab === "about" || key === "name")
                  .map(([key, label, current]) => (
                    <div className="detail-section" key={key}>
                      <strong>{label}</strong>
                      {key === "name" &&
                      channel.name === "general" &&
                      channel.is_member &&
                      details?.creator !== currentUserId &&
                      !users.some(
                        (u) =>
                          u.id === currentUserId && (u.is_admin || u.is_owner),
                      ) ? (
                        <span className="detail-edit-note">
                          Only workspace admins can rename #general
                        </span>
                      ) : channel.is_member && !channel.is_archived ? (
                        <button
                          className="detail-edit"
                          aria-label={`Edit ${label}`}
                          onClick={(event) => {
                            editButton.current = event.currentTarget;
                            setEditing(key);
                            setValue(current);
                          }}
                        >
                          Edit
                        </button>
                      ) : null}
                      <p>{current || `Add a ${label.toLowerCase()}`}</p>
                    </div>
                  ))}
              </div>
            ) : channel.is_im ? (
              tab === "about" ? (
                <div className="details-group">
                  <div className="detail-section">
                    <strong>Topic</strong>
                    <p>{channel.topic?.value || "No topic"}</p>
                  </div>
                  {imUser ? (
                    <div className="detail-section">
                      <p>
                        {formatDateTime(
                          new Date(
                            (worldTime + (imUser.tz_offset ?? 0)) * 1000,
                          ),
                          { hour: "numeric", minute: "2-digit" },
                          "UTC",
                        )}{" "}
                        local time
                      </p>
                      {imUser.profile?.email ? (
                        <p>
                          <a href={`mailto:${imUser.profile.email}`}>
                            {imUser.profile.email}
                          </a>
                        </p>
                      ) : null}
                      <button
                        type="button"
                        onClick={() => setProfileId(imUser.id)}
                      >
                        View full profile
                      </button>
                    </div>
                  ) : null}
                  {channel.is_member ? (
                    <div className="detail-section">
                      <button type="button" onClick={() => setAddingToDm(true)}>
                        <Icon name="people" /> Add people to this conversation
                      </button>
                    </div>
                  ) : null}
                </div>
              ) : null
            ) : (
              <>
                <div className="detail-section">
                  <strong>Conversation name</strong>
                  {channel.is_mpim &&
                  channel.is_member &&
                  !channel.is_archived ? (
                    <button
                      className="detail-edit"
                      aria-label="Edit conversation name"
                      onClick={(event) => {
                        editButton.current = event.currentTarget;
                        setEditing("name");
                        setValue(channel.group_display_name ?? "");
                        setExpectedName(channel.group_display_name ?? "");
                      }}
                    >
                      Edit
                    </button>
                  ) : null}
                  <p>{channel.group_display_name || "Add a name"}</p>
                </div>
                {channel.is_mpim ? (
                  <div className="detail-section">
                    <strong>Topic</strong>
                    {channel.is_member && !channel.is_archived ? (
                      <button
                        className="detail-edit"
                        aria-label="Edit Topic"
                        onClick={(event) => {
                          editButton.current = event.currentTarget;
                          setEditing("topic");
                          setValue(channel.topic?.value ?? "");
                        }}
                      >
                        Edit
                      </button>
                    ) : null}
                    <p>{channel.topic?.value || "Add a topic"}</p>
                  </div>
                ) : null}
              </>
            )}
            {tab === "settings" ? (
              <div className="detail-section details-settings-extra">
                <strong>Huddles</strong>
                <Unavailable name="Allow huddles">
                  Allow huddles in this {isChannel ? "channel" : "conversation"}
                </Unavailable>
                {isChannel &&
                !channel.is_private &&
                channel.is_member &&
                !channel.is_archived ? (
                  <button
                    type="button"
                    disabled={busy || managementUnknown}
                    onClick={() => setDanger("private")}
                  >
                    Change to a private channel
                  </button>
                ) : null}
              </div>
            ) : null}
            {isChannel && tab === "settings" ? (
              <div className="detail-section">
                {channel.is_archived ? (
                  <button
                    disabled={busy}
                    onClick={() => void manage("unarchive")}
                  >
                    Unarchive channel
                  </button>
                ) : channel.is_member ? (
                  <>
                    <button
                      ref={archiveButton}
                      disabled={busy || managementUnknown}
                      onClick={() => setConfirmArchive(true)}
                    >
                      Archive channel
                    </button>
                  </>
                ) : (
                  <button disabled={busy} onClick={() => void manage("join")}>
                    Join channel
                  </button>
                )}
                {channel.name !== "general" ? (
                  <button
                    type="button"
                    className="details-delete-channel"
                    disabled={busy || managementUnknown}
                    onClick={() => setDanger("delete")}
                  >
                    Delete this channel
                  </button>
                ) : null}
              </div>
            ) : null}
            {tab === "about" ? (
              <>
                {isChannel ? (
                  <div
                    className={`detail-section${isChannel ? " detail-created" : ""}${isChannel && channel.is_member && !channel.is_archived ? " has-leave" : ""}`}
                  >
                    <strong>Created by</strong>
                    <p>
                      {usersById.get(details.creator)?.real_name ??
                        details.creator}{" "}
                      ·{" "}
                      {formatDateTime(new Date(details.created * 1000), {
                        month: "long",
                        day: "numeric",
                        year: "numeric",
                      })}
                    </p>
                  </div>
                ) : null}
                {isChannel && channel.is_member && !channel.is_archived ? (
                  <div className="detail-section detail-leave">
                    <button
                      disabled={busy}
                      onClick={() => void manage("leave")}
                    >
                      Leave channel
                    </button>
                  </div>
                ) : null}
                <p className="details-channel-id">
                  Channel ID: {channel.id}{" "}
                  <button
                    type="button"
                    onClick={() =>
                      void copyText(channel.id).then((ok) =>
                        setCopied(
                          ok ? "Copied to clipboard" : "Could not copy",
                        ),
                      )
                    }
                  >
                    <Icon name="copy" /> Copy channel ID
                  </button>
                  {copied ? <span role="status"> {copied}</span> : null}
                </p>
              </>
            ) : null}
          </div>
        ) : (
          <div className="details-content">
            <label>
              <span className="sr-only">
                {tab === "apps" ? "Find agents and apps" : "Find people"}
              </span>
              <input
                type="search"
                placeholder={
                  tab === "apps" ? "Find agents and apps" : "Find people"
                }
                value={search}
                onChange={(event) => setSearch(event.target.value)}
              />
            </label>
            {(isChannel || channel.is_mpim) &&
            channel.is_member &&
            !channel.is_archived &&
            tab !== "apps" ? (
              <button
                className="members-add"
                ref={inviteButton}
                disabled={busy}
                onClick={() =>
                  channel.is_mpim ? setAddingToDm(true) : setInviting(true)
                }
              >
                Add people
              </button>
            ) : null}
            <ul className="members-list">
              {matchingMembers.map((id) => (
                <li key={id}>
                  <button
                    ref={(node) => {
                      if (
                        node &&
                        restoreMemberFocus.current &&
                        memberButton.current?.dataset.memberId === id
                      )
                        memberButton.current = node;
                    }}
                    data-member-id={id}
                    onClick={(event) => {
                      memberButton.current = event.currentTarget;
                      setProfileId(id);
                    }}
                  >
                    <span className="member-avatar" aria-hidden="true">
                      {(usersById.get(id)?.real_name ?? id).slice(0, 1)}
                    </span>
                    {usersById.get(id)?.real_name ?? id}
                  </button>
                </li>
              ))}
            </ul>
            {!matchingMembers.length ? (
              <p role="status">
                {tab === "apps"
                  ? search.trim()
                    ? "No agents or apps found."
                    : "No agents or apps have been added to this conversation yet."
                  : details.members.length
                    ? "No people found."
                    : "No members."}
              </p>
            ) : null}
          </div>
        )}
      </div>
      {tabs
        .filter((item) => item !== tab)
        .map((item) => (
          <div
            key={item}
            role="tabpanel"
            id={`details-panel-${item}`}
            aria-labelledby={`details-tab-${item}`}
            hidden
          />
        ))}
      {inviting && details ? (
        <InvitePeople
          channel={channel}
          canReplace={details.creator === currentUserId}
          users={users.filter(
            (user) =>
              !user.deleted &&
              user.id !== currentUserId &&
              !details.members.includes(user.id),
          )}
          busy={busy}
          error={managementError}
          unknown={managementUnknown}
          onCancel={() => {
            setInviting(false);
            inviteButton.current?.focus();
          }}
          onInvite={(ids) => void manage("invite", { users: ids.join(",") })}
          onReplace={(ids) => void manage("replacePrivate", { users: ids })}
        />
      ) : null}
      {addingToDm && details ? (
        <AddToConversation
          users={users.filter(
            (user) => !user.deleted && !details.members.includes(user.id),
          )}
          existing={details.members.filter((id) => id !== currentUserId)}
          onClose={() => setAddingToDm(false)}
        />
      ) : null}
      {editing ? (
        <dialog
          ref={editDialog}
          className="channel-edit-dialog"
          aria-labelledby="channel-edit-title"
          onCancel={(event) => {
            event.preventDefault();
            event.stopPropagation();
            if (!busy) cancelEdit();
          }}
        >
          <form
            onSubmit={(event) => {
              event.preventDefault();
              void manage(
                editing === "name"
                  ? channel.is_mpim
                    ? "groupName"
                    : "rename"
                  : editing === "topic"
                    ? "setTopic"
                    : "setPurpose",
                {
                  [editing]: value,
                  ...(editing === "name" && channel.is_mpim
                    ? { expected_name: expectedName }
                    : {}),
                },
              );
            }}
          >
            <header>
              <h2 id="channel-edit-title">
                {editing === "name" && isChannel ? (
                  "Rename this channel"
                ) : (
                  <>
                    Edit{" "}
                    {editing === "purpose"
                      ? "description"
                      : editing === "name"
                        ? channel.is_mpim
                          ? "conversation name"
                          : "channel name"
                        : "topic"}
                  </>
                )}
              </h2>
              <button
                type="button"
                aria-label="Close edit"
                disabled={busy}
                onClick={cancelEdit}
              >
                ×
              </button>
            </header>
            <label>
              <span className="sr-only">
                {editing === "purpose"
                  ? "Description"
                  : editing === "name"
                    ? channel.is_mpim
                      ? "Conversation name"
                      : "Channel name"
                    : "Topic"}
              </span>
              <input
                autoFocus
                value={value}
                onChange={(event) =>
                  setValue(
                    editing === "name" && isChannel
                      ? event.target.value.toLowerCase().replace(/\s/g, "-")
                      : event.target.value,
                  )
                }
                maxLength={editing === "name" ? 80 : 250}
                placeholder={
                  editing === "name"
                    ? channel.is_mpim
                      ? "Conversation name"
                      : "Channel name"
                    : editing === "topic"
                      ? "Add a topic"
                      : "Add a description"
                }
              />
            </label>
            <p>
              {editing === "topic"
                ? `Let people know what ${isChannel ? "#" : ""}${channel.name} is focused on right now (ex. a project milestone). Topics are always visible in the header.`
                : editing === "purpose"
                  ? "Let people know what this channel is for."
                  : channel.is_mpim
                    ? "This will be visible to all participants."
                    : "Names must be lowercase, without spaces or periods, and can't be longer than 80 characters."}
            </p>
            {managementError ? (
              <p role="alert">
                {managementError}{" "}
                {managementUnknown ? (
                  <button
                    type="button"
                    onClick={() => window.location.reload()}
                  >
                    Reload
                  </button>
                ) : null}
              </p>
            ) : null}
            <div className="channel-edit-actions">
              <button type="button" disabled={busy} onClick={cancelEdit}>
                Cancel
              </button>
              <button
                type="submit"
                className="channel-edit-save"
                disabled={
                  busy ||
                  managementUnknown ||
                  (editing === "name" &&
                    isChannel &&
                    (!value.trim() || value === channel.name))
                }
              >
                {editing === "name" && isChannel ? "Save Changes" : "Save"}
              </button>
            </div>
          </form>
        </dialog>
      ) : null}
      {danger ? (
        <ConfirmDialog
          title={
            danger === "delete"
              ? "Delete channel?"
              : "Change to a private channel?"
          }
          busy={busy}
          onCancel={() => {
            setDanger(undefined);
            setDeleteChecked(false);
          }}
          confirmLabel={
            danger === "delete" ? "Delete Channel" : "Change to Private"
          }
          confirmDisabled={
            busy || managementUnknown || (danger === "delete" && !deleteChecked)
          }
          onConfirm={() =>
            void manage(
              danger === "delete" ? "delete" : "convertToPrivate",
            ).then((ok) => ok && setDanger(undefined))
          }
        >
          {danger === "delete" ? (
            <>
              <p>
                When you delete a channel, all messages from this channel will
                be removed immediately. This can't be undone. Keep in mind that:
              </p>
              <ul>
                <li>Any files uploaded to this channel won't be removed</li>
                <li>
                  You can{" "}
                  <button
                    type="button"
                    className="link-button"
                    onClick={() => {
                      setDanger(undefined);
                      setConfirmArchive(true);
                    }}
                  >
                    archive a channel instead
                  </button>{" "}
                  without removing its messages
                </li>
              </ul>
              <label>
                <input
                  type="checkbox"
                  checked={deleteChecked}
                  onChange={(event) => setDeleteChecked(event.target.checked)}
                />{" "}
                Yes, permanently delete the channel
              </label>
            </>
          ) : (
            <>
              <p>
                Keep in mind that when you make #{channel.name} a private
                channel:
              </p>
              <ul>
                <li>
                  No changes will be made to the channel's history or members
                </li>
                <li>
                  All files shared in this channel up until this point will be
                  publicly accessible to everyone in the workspace
                </li>
              </ul>
            </>
          )}
          {managementError ? <p role="alert">{managementError}</p> : null}
        </ConfirmDialog>
      ) : null}
      {confirmArchive ? (
        <dialog
          ref={confirmation}
          className="archive-confirmation"
          role="alertdialog"
          aria-labelledby="archive-title"
          aria-describedby="archive-description"
          onCancel={(event) => {
            event.preventDefault();
            event.stopPropagation();
            if (!busy) cancelArchive();
          }}
        >
          <h2 id="archive-title">Archive this channel?</h2>
          <div id="archive-description">
            <p>Archiving #{channel.name} archives it for everyone.</p>
            <ul>
              <li>No one can send messages to this channel.</li>
              <li>
                The channel remains available in the archived channel list and
                can be unarchived later.
              </li>
            </ul>
          </div>
          <div className="archive-actions">
            <button autoFocus disabled={busy} onClick={cancelArchive}>
              Cancel
            </button>
            <button
              className="archive-confirm"
              disabled={busy || managementUnknown}
              onClick={() => void manage("archive")}
            >
              {busy ? "Archiving…" : "Archive Channel"}
            </button>
          </div>
        </dialog>
      ) : null}
    </dialog>
  );
}

/** B1: a small modal confirm used by Delete channel / Change to private. */
function ConfirmDialog({
  title,
  children,
  busy,
  confirmLabel,
  confirmDisabled,
  onCancel,
  onConfirm,
}: {
  title: string;
  children: ReactNode;
  busy: boolean;
  confirmLabel: string;
  confirmDisabled: boolean;
  onCancel(): void;
  onConfirm(): void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  return (
    <dialog
      ref={ref}
      className="archive-confirmation"
      aria-labelledby="danger-title"
      onCancel={(event) => {
        event.preventDefault();
        event.stopPropagation();
        if (!busy) onCancel();
      }}
    >
      <header className="danger-header">
        <h2 id="danger-title">{title}</h2>
        <button
          type="button"
          aria-label="Close"
          disabled={busy}
          onClick={onCancel}
        >
          ×
        </button>
      </header>
      <div>{children}</div>
      <div className="archive-actions">
        <button type="button" autoFocus disabled={busy} onClick={onCancel}>
          Cancel
        </button>
        <button
          type="button"
          className="archive-confirm"
          disabled={confirmDisabled}
          onClick={onConfirm}
        >
          {confirmLabel}
        </button>
      </div>
    </dialog>
  );
}

/** B1 (CH7): "Add people to this conversation" — picks people and opens a new
 * group DM with everyone (the original DM stays). */
function AddToConversation({
  users,
  existing,
  onClose,
}: {
  users: BootstrapUser[];
  existing: string[];
  onClose(): void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [query, setQuery] = useState("");
  const [picked, setPicked] = useState<BootstrapUser[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  const room = 8 - existing.length - picked.length;
  const q = query.trim().replace(/^@/, "").toLowerCase();
  const matches = q
    ? users.filter(
        (user) =>
          !picked.some((item) => item.id === user.id) &&
          `${user.real_name} ${user.name}`.toLowerCase().includes(q),
      )
    : [];
  async function next() {
    setBusy(true);
    setError("");
    try {
      const id = await openDm([...existing, ...picked.map((user) => user.id)]);
      onClose();
      window.dispatchEvent(
        new CustomEvent("chatter:open-conversation", { detail: id }),
      );
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "Could not open the conversation.",
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <dialog
      ref={ref}
      className="invite-dialog"
      aria-labelledby="add-dm-title"
      onCancel={(event) => {
        event.preventDefault();
        event.stopPropagation();
        if (!busy) onClose();
      }}
    >
      <header>
        <h2 id="add-dm-title">Add people to this conversation</h2>
        <button
          type="button"
          aria-label="Close"
          disabled={busy}
          onClick={onClose}
        >
          ×
        </button>
      </header>
      <div className="invite-body">
        <div className="invite-input">
          {picked.map((user) => (
            <span className="invite-chip" key={user.id}>
              {user.real_name}
              <button
                type="button"
                aria-label={`Remove ${user.real_name}`}
                onClick={() =>
                  setPicked(picked.filter((item) => item.id !== user.id))
                }
              >
                ×
              </button>
            </span>
          ))}
          <input
            autoFocus
            role="combobox"
            aria-label="Add people"
            aria-expanded={matches.length > 0}
            aria-controls="add-dm-options"
            placeholder="ex. Matt or @mbrewer"
            value={query}
            disabled={busy || room <= 0}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && matches[0]) {
                event.preventDefault();
                setPicked([...picked, matches[0]]);
                setQuery("");
              }
            }}
          />
        </div>
        {matches.length ? (
          <div
            id="add-dm-options"
            role="listbox"
            aria-label="People"
            className="invite-suggestions"
          >
            {matches.map((user) => (
              <div
                key={user.id}
                role="option"
                aria-selected={false}
                className="invite-option"
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => {
                  setPicked([...picked, user]);
                  setQuery("");
                }}
              >
                {user.real_name}
              </div>
            ))}
          </div>
        ) : null}
        <p className="invite-note">
          DMs can have up to 9 people (including you).
        </p>
        {error ? <p role="alert">{error}</p> : null}
        <footer>
          <button
            type="button"
            className="invite-add"
            disabled={busy || !picked.length}
            onClick={() => void next()}
          >
            Next
          </button>
        </footer>
      </div>
    </dialog>
  );
}

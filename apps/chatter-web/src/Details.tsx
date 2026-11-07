import { useEffect, useRef, useState } from "react";
import {
  loadDetails,
  loadProfile,
  type BootstrapUser,
  type Channel,
  type User,
} from "./api";
import { InvitePeople } from "./InvitePeople";
import { Profile, type ExistingDm } from "./Profile";
import { Icon, Unavailable } from "./icons";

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
}: Props) {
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
  const [tab, setTab] = useState<"about" | "members" | "apps" | "settings">(
    initialMembers ? "members" : "about",
  );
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
  const tabs = isChannel
    ? (["about", "members", "settings"] as const)
    : channel.is_mpim
      ? (["about", "members", "apps"] as const)
      : (["about", "members"] as const);
  const usersById = new Map(users.map((user) => [user.id, user]));
  const matchingMembers =
    details?.members.filter((id) => {
      const user = usersById.get(id);
      if (
        channel.is_mpim &&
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
      {channel.is_mpim ? (
        <div className="details-group-actions">
          <Unavailable name="Star conversation">
            <Icon name="star" />
          </Unavailable>
          <Unavailable name="Conversation notifications">
            <Icon name="bell" /> All new posts
          </Unavailable>
          <Unavailable name="Huddle">
            <Icon name="headphones" /> Huddle
          </Unavailable>
        </div>
      ) : null}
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
                ? `Members ${details ? details.members.filter((id) => !channel.is_mpim || !usersById.get(id)?.is_bot).length : ""}`
                : item === "apps"
                  ? `Agents & apps ${details ? details.members.filter((id) => usersById.get(id)?.is_bot).length : ""}`
                  : "Settings"}
          </button>
        ))}
        {channel.is_mpim ? (
          <>
            <Unavailable name="Tabs">Tabs</Unavailable>
            <Unavailable name="Settings">Settings</Unavailable>
          </>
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
                ← {tab === "apps" ? "Agents & apps" : "Members"}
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
                      {channel.is_member && !channel.is_archived ? (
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
              </div>
            ) : null}
            {tab === "about" ? (
              <>
                {!channel.is_mpim ? (
                  <div
                    className={`detail-section${isChannel ? " detail-created" : ""}${isChannel && channel.is_member && !channel.is_archived ? " has-leave" : ""}`}
                  >
                    <strong>Created by</strong>
                    <p>
                      {usersById.get(details.creator)?.real_name ??
                        details.creator}{" "}
                      · {new Date(details.created * 1000).toLocaleDateString()}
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
                <p>
                  {channel.is_mpim ? "Channel ID" : "Conversation ID"}:{" "}
                  {channel.id}
                </p>
              </>
            ) : null}
          </div>
        ) : (
          <div className="details-content">
            <label>
              <span className="sr-only">Find people</span>
              <input
                type="search"
                placeholder="Find people"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
              />
            </label>
            {isChannel && channel.is_member && !channel.is_archived ? (
              <button
                className="members-add"
                ref={inviteButton}
                disabled={busy}
                onClick={() => setInviting(true)}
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
                {details.members.length ? "No people found." : "No members."}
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
                Edit{" "}
                {editing === "purpose"
                  ? "description"
                  : editing === "name"
                    ? channel.is_mpim
                      ? "conversation name"
                      : "channel name"
                    : "topic"}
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
                onChange={(event) => setValue(event.target.value)}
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
                    : "Channel names must be lowercase, without spaces or periods."}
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
                disabled={busy || managementUnknown}
              >
                Save
              </button>
            </div>
          </form>
        </dialog>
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

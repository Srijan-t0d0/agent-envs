import { useEffect, useRef, useState } from "react";
import { loadProfile, savePreferences, setOwnPresence, type User } from "./api";
import { Icon, Unavailable } from "./icons";
import {
  formatClock,
  preferences,
  preferencesSaved,
  statusGlyph,
} from "./identity-display";

/** Which own-profile section an edit opens (Slack edits the profile in sections). */
export type ProfileSection =
  | "header"
  | "pronunciation"
  | "contact"
  | "about"
  | "start";

function formatStartDate(value: string) {
  const date = new Date(`${value}T00:00:00Z`);
  return Number.isFinite(date.getTime())
    ? new Intl.DateTimeFormat("en-US", {
        year: "numeric",
        month: "long",
        day: "numeric",
        timeZone: "UTC",
      }).format(date)
    : value;
}

/** Profile › More › View files: Search's Files tab filtered to this person (via the URL + popstate). */
function viewFiles(userId: string) {
  const url = new URL(window.location.href);
  for (const name of [
    "message",
    "thread",
    "tab",
    "stype",
    "from",
    "in",
    "date",
    "on",
    "has",
    "sort",
  ])
    url.searchParams.delete(name);
  url.searchParams.set("view", "search");
  url.searchParams.set("q", "");
  url.searchParams.set("stype", "files");
  url.searchParams.set("from", userId);
  window.history.pushState(null, "", url);
  window.dispatchEvent(new PopStateEvent("popstate"));
}
/** Own-profile extras for the More menu. */
type OwnActions = {
  away?: boolean;
  onPreferences?(): void;
  onChanged?(): void;
};

/** The profile "More" menu (Slack's order); the own profile adds preferences and away. */
function MoreMenu({ user, own }: { user: User; own?: OwnActions }) {
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  async function copy(value: string, label: string) {
    setOpen(false);
    try {
      await navigator.clipboard.writeText(value);
      setNote(`${label} copied.`);
    } catch {
      setNote(`Could not copy. ${label}: ${value}`);
    }
  }
  const display = user.profile?.display_name || user.name;
  const link = `${window.location.origin}/team/${user.id}`;
  function run(action: () => void) {
    setOpen(false);
    action();
  }
  return (
    <div
      className="profile-more"
      ref={root}
      onKeyDown={(event) => {
        if (event.key === "Escape" && open) {
          event.stopPropagation();
          setOpen(false);
        }
      }}
    >
      <button
        aria-label="More"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <Icon name="more" />
      </button>
      {open ? (
        <div
          className="profile-more-menu"
          role="menu"
          aria-label="More profile actions"
        >
          <button
            role="menuitem"
            autoFocus
            onClick={() => void copy(`@${display}`, "Display name")}
          >
            Copy display name: @{display}
          </button>
          {own ? (
            <>
              <button
                role="menuitem"
                disabled={!own.onPreferences}
                onClick={() => run(() => own.onPreferences?.())}
              >
                View preferences
              </button>
              <Unavailable name="Account settings">
                Account settings
              </Unavailable>
              <button
                role="menuitem"
                onClick={() => run(() => viewFiles(user.id))}
              >
                View your files
              </button>
              <button
                role="menuitem"
                onClick={() =>
                  run(() => {
                    void setOwnPresence(own.away ? "auto" : "away")
                      .then(() => own.onChanged?.())
                      .catch(() =>
                        setNote("Could not change your availability."),
                      );
                  })
                }
              >
                {own.away ? "Set yourself active" : "Set yourself away"}
              </button>
            </>
          ) : (
            <button
              role="menuitem"
              onClick={() => run(() => viewFiles(user.id))}
            >
              View files
            </button>
          )}
          <button
            role="menuitem"
            onClick={() => void copy(user.id, "Member ID")}
          >
            Copy member ID
          </button>
          <button
            role="menuitem"
            onClick={() => void copy(link, "Link to profile")}
          >
            Copy link to profile
          </button>
        </div>
      ) : null}
      {note ? (
        <span className="sr-only" role="status">
          {note}
        </span>
      ) : null}
    </div>
  );
}

/** Own profile › View as: preview the profile as a coworker or an external contact. */
function ViewAsMenu({
  team,
  value,
  onChange,
}: {
  team: string;
  value: "coworker" | "external";
  onChange(next: "coworker" | "external"): void;
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  return (
    <div
      className="profile-more"
      ref={root}
      onKeyDown={(event) => {
        if (event.key === "Escape" && open) {
          event.stopPropagation();
          setOpen(false);
        }
      }}
    >
      <button
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        View as ▾
      </button>
      {open ? (
        <div className="profile-more-menu" role="menu" aria-label="View as">
          {(
            [
              ["coworker", `A coworker at ${team}`],
              ["external", "A contact from other organizations"],
            ] as const
          ).map(([option, label], index) => (
            <button
              key={option}
              role="menuitemradio"
              aria-checked={value === option}
              autoFocus={index === 0}
              onClick={() => {
                setOpen(false);
                onChange(option);
              }}
            >
              <span aria-hidden="true">{value === option ? "✓ " : ""}</span>
              {label}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}

/** VIP: messages from VIPs notify even when notifications are limited. */
function VipToggle({ user }: { user: User }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const vips = preferences().vip_users ?? [];
  const on = vips.includes(user.id);
  return (
    <>
      <button
        aria-pressed={on}
        disabled={busy}
        title={on ? "Remove from your VIPs" : "Add to your VIPs"}
        onClick={async () => {
          setBusy(true);
          setError("");
          try {
            preferencesSaved(
              await savePreferences({
                vip_users: on
                  ? vips.filter((id) => id !== user.id)
                  : [...vips, user.id],
              }),
            );
          } catch (reason) {
            setError(
              reason instanceof Error
                ? reason.message
                : "Could not update VIPs.",
            );
          } finally {
            setBusy(false);
          }
        }}
      >
        {on ? <span aria-hidden="true">★ </span> : null}VIP
      </button>
      {error ? <p role="alert">{error}</p> : null}
    </>
  );
}

/** The signed-in member's own Profile panel, opened from the avatar menu. */
export function OwnProfilePanel({
  userId,
  worldTime,
  refreshKey,
  existingDm,
  onMessage,
  onEditProfile,
  onSetStatus,
  onClose,
  team = "Chatter",
  away,
  onPreferences,
  onChanged,
}: {
  team?: string;
  away?: boolean;
  onPreferences?(): void;
  onChanged?(): void;
  userId: string;
  worldTime: number;
  refreshKey: number;
  existingDm: ExistingDm;
  onMessage(id: string): void;
  onEditProfile(section?: ProfileSection): void;
  onSetStatus(): void;
  onClose(): void;
}) {
  const [user, setUser] = useState<User>();
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    setError("");
    loadProfile(userId, controller.signal)
      .then(setUser)
      .catch((reason: unknown) => {
        if (!controller.signal.aborted)
          setError(
            reason instanceof Error ? reason.message : "Profile unavailable.",
          );
      });
    return () => controller.abort();
  }, [userId, refreshKey]);
  return (
    <aside
      className="own-profile-panel"
      aria-label="Profile"
      onKeyDown={(event) => {
        if (event.key === "Escape" && !event.defaultPrevented) onClose();
      }}
    >
      <header>
        <h1>Profile</h1>
        <button autoFocus aria-label="Close profile" onClick={onClose}>
          ×
        </button>
      </header>
      {error ? (
        <p role="alert">{error}</p>
      ) : !user ? (
        <p role="status">Loading profile…</p>
      ) : (
        <Profile
          user={user}
          currentUserId={userId}
          worldTime={worldTime}
          onMessage={onMessage}
          existingDm={existingDm}
          onEditProfile={onEditProfile}
          onSetStatus={onSetStatus}
          team={team}
          own={{ away, onPreferences, onChanged }}
        />
      )}
    </aside>
  );
}

export type ExistingDm = (id: string) => {
  id: string;
  label: string;
  participantCount: number;
  open(): void;
}[];

export function Profile({
  user,
  currentUserId,
  worldTime,
  onMessage,
  existingDm,
  onEditProfile,
  onSetStatus,
  team = "Chatter",
  own,
}: {
  team?: string;
  own?: OwnActions;
  onEditProfile?(section?: ProfileSection): void;
  onSetStatus?(): void;
  user: User;
  currentUserId: string;
  worldTime: number;
  onMessage(id: string): void;
  existingDm: ExistingDm;
}) {
  const profile = user.profile;
  const [copy, setCopy] = useState<"copied" | "failed">();
  const [viewAs, setViewAs] = useState<"coworker" | "external">("coworker");
  const conversations = existingDm(user.id);
  const self = user.id === currentUserId;
  // "View as › A contact from other organizations" previews the external view: no edits or contact details.
  const external = self && viewAs === "external";
  const editable = self && !!onEditProfile && !external;
  const localDate = new Date((worldTime + (user.tz_offset ?? 0)) * 1000);
  const localTime =
    user.tz_offset !== undefined && Number.isFinite(localDate.getTime())
      ? formatClock(localDate, "UTC")
      : undefined;
  return (
    <div className="profile-content">
      <div className="profile-avatar" aria-hidden="true">
        {user.real_name.slice(0, 1)}
      </div>
      <h2>
        {user.real_name}
        {profile?.pronouns ? (
          <span className="profile-pronouns"> ({profile.pronouns})</span>
        ) : null}
      </h2>
      {editable ? (
        <button
          className="profile-edit-link"
          aria-label="Edit Header Section"
          onClick={() => onEditProfile?.("header")}
        >
          Edit
        </button>
      ) : null}
      {profile?.name_pronunciation ? (
        <p className="profile-pronunciation">
          Pronounced {profile.name_pronunciation}
        </p>
      ) : editable ? (
        <button
          className="profile-edit-link"
          onClick={() => onEditProfile?.("pronunciation")}
        >
          Add name pronunciation
        </button>
      ) : null}
      {profile?.display_name && profile.display_name !== user.real_name ? (
        <p className="profile-display-name">@{profile.display_name}</p>
      ) : null}
      {user.is_invited_user ? <p>Invited member</p> : null}
      {profile?.title ? <p>{profile.title}</p> : null}
      {profile?.status_text || profile?.status_emoji ? (
        <p className="profile-status">
          {statusGlyph(profile.status_emoji)} {profile.status_text}
          {profile.status_expiration ? (
            <small>
              {" "}
              · Until {formatClock(new Date(profile.status_expiration * 1000))}
            </small>
          ) : null}
        </p>
      ) : null}
      {localTime ? (
        <p className="profile-local-time" title={user.tz_label}>
          <Icon name="clock" /> {localTime} local time
        </p>
      ) : null}
      <div className="profile-actions">
        {self && onSetStatus ? (
          <button onClick={onSetStatus}>Set a status</button>
        ) : null}
        {self && onEditProfile && !onSetStatus ? (
          <button onClick={() => onEditProfile?.("header")}>
            Edit Profile
          </button>
        ) : null}
        {self && onSetStatus ? null : (
          <button
            onClick={() => onMessage(user.id)}
            disabled={user.deleted}
            title={user.deleted ? "Deactivated account" : undefined}
          >
            {user.deleted
              ? "Deactivated account"
              : user.id === currentUserId
                ? "Message yourself"
                : "Message"}
          </button>
        )}
        {self ? (
          onSetStatus ? (
            <ViewAsMenu team={team} value={viewAs} onChange={setViewAs} />
          ) : null
        ) : (
          <>
            {!user.deleted && !user.is_bot ? <VipToggle user={user} /> : null}
            <Unavailable name="Huddle">
              <Icon name="headphones" /> Huddle
            </Unavailable>
          </>
        )}
        <MoreMenu user={user} own={self ? own : undefined} />
      </div>
      {external ? (
        <p className="profile-muted" role="status">
          You're viewing your profile as a contact from other organizations.
        </p>
      ) : null}
      {!external && (profile?.email || profile?.phone || editable) ? (
        <section className="profile-contact">
          <div className="profile-section-head">
            <h3>Contact information</h3>
            {editable ? (
              <button
                className="profile-edit-link"
                aria-label="Edit Contact Information"
                onClick={() => onEditProfile?.("contact")}
              >
                Edit
              </button>
            ) : null}
          </div>
          {profile?.email ? (
            <p className="profile-email">
              <span>
                <strong>Email Address</strong>
                <br />
                <a href={`mailto:${encodeURIComponent(profile.email)}`}>
                  {profile.email}
                </a>
              </span>
              <button
                className="profile-copy"
                aria-label="Copy email address"
                title={copy === "copied" ? "Copied" : "Copy email address"}
                onClick={async () => {
                  try {
                    await navigator.clipboard.writeText(profile.email);
                    setCopy("copied");
                  } catch {
                    setCopy("failed");
                  }
                }}
              >
                <Icon name="files" />
              </button>
            </p>
          ) : null}
          {copy === "copied" ? (
            <span className="sr-only" role="status">
              Email address copied.
            </span>
          ) : copy === "failed" ? (
            <p role="alert">
              Could not copy. Select and copy the email address.
            </p>
          ) : null}
          {profile?.phone ? (
            <p>
              <strong>Phone</strong>
              <br />
              {profile.phone}
            </p>
          ) : null}
        </section>
      ) : null}
      {profile?.about_me || editable ? (
        <section className="profile-contact profile-about">
          <div className="profile-section-head">
            <h3>About me</h3>
            {editable ? (
              <button
                className="profile-edit-link"
                aria-label="Edit about me"
                onClick={() => onEditProfile?.("about")}
              >
                Edit
              </button>
            ) : null}
          </div>
          {profile?.about_me ? (
            <p>{profile.about_me}</p>
          ) : (
            <p className="profile-muted">
              Tell people a little about yourself.
            </p>
          )}
        </section>
      ) : null}
      {profile?.start_date ? (
        <section className="profile-contact">
          <div className="profile-section-head">
            <h3>Start date</h3>
            {editable ? (
              <button
                className="profile-edit-link"
                aria-label="Edit Start Date"
                onClick={() => onEditProfile?.("start")}
              >
                Edit
              </button>
            ) : null}
          </div>
          <p>{formatStartDate(profile.start_date)}</p>
        </section>
      ) : editable ? (
        <button
          className="profile-edit-link profile-add-start"
          onClick={() => onEditProfile?.("start")}
        >
          Add Start Date
        </button>
      ) : null}
      {conversations.length ? (
        <section className="profile-contact profile-conversations">
          <h3>Recent DMs</h3>
          {conversations.map((conversation) => (
            <button key={conversation.id} onClick={conversation.open}>
              <span className="profile-conversation-avatar" aria-hidden="true">
                {conversation.participantCount > 1
                  ? conversation.participantCount
                  : conversation.label.slice(0, 1)}
              </span>
              {conversation.label}
            </button>
          ))}
        </section>
      ) : null}
    </div>
  );
}

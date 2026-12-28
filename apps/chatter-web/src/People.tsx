import { useEffect, useRef, useState } from "react";
import { inviteToWorkspace, loadPeople, loadProfile, type User } from "./api";
import { Profile, type ExistingDm, type ProfileSection } from "./Profile";
import {
  formatClock,
  formatShortDateTime,
  statusGlyph,
} from "./identity-display";
import { Unavailable } from "./icons";

type DirectoryTab = "people" | "external" | "invitations";
const DIRECTORY_TABS = [
  ["people", "People"],
  ["channels", "Channels"],
  ["external", "External"],
  ["invitations", "Invitations"],
] as const;

/** The Directories tab strip shown above Directories › Channels (rendered by App). Other tabs
 * open Directories at that tab through the URL (view=people&dtab=…) and a popstate. */
export function DirectoryTabs() {
  return (
    <div className="directory-tabs" role="tablist" aria-label="Directories">
      {DIRECTORY_TABS.map(([id, label]) => (
        <button
          key={id}
          type="button"
          role="tab"
          className={id === "channels" ? "people-tab" : undefined}
          aria-selected={id === "channels"}
          onClick={() => {
            if (id === "channels") return;
            const url = new URL(window.location.href);
            url.searchParams.delete("message");
            url.searchParams.set("view", "people");
            url.searchParams.set("dtab", id);
            window.history.pushState(null, "", url);
            window.dispatchEvent(new PopStateEvent("popstate"));
          }}
        >
          {label}
        </button>
      ))}
    </div>
  );
}

/** Slack's "Invite people to {workspace}" dialog: one or more email addresses. */
export function InviteDialog({
  onClose,
  onInvited,
}: {
  onClose(): void;
  onInvited(people: User[]): void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  const emails = text
    .split(/[\s,;]+/)
    .map((item) => item.trim())
    .filter(Boolean);
  return (
    <dialog
      ref={dialog}
      className="identity-dialog"
      aria-label="Invite people"
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <header>
        <h2>Invite people</h2>
        <button type="button" aria-label="Close" onClick={onClose}>
          ×
        </button>
      </header>
      <form
        onSubmit={async (event) => {
          event.preventDefault();
          setBusy(true);
          setError("");
          try {
            onInvited(await inviteToWorkspace(emails));
          } catch (reason) {
            setError(
              reason instanceof Error
                ? reason.message
                : "Could not send invitations.",
            );
            setBusy(false);
          }
        }}
      >
        <label>
          To:
          <textarea
            autoFocus
            rows={3}
            placeholder="name@gmail.com"
            value={text}
            onChange={(event) => setText(event.target.value)}
          />
        </label>
        {error ? <p role="alert">{error}</p> : null}
        <footer>
          <button type="button" onClick={onClose}>
            Cancel
          </button>
          <button
            type="submit"
            className="primary"
            disabled={busy || !emails.length}
          >
            Send
          </button>
        </footer>
      </form>
    </dialog>
  );
}

type Props = {
  refreshKey?: number;
  onEditProfile?(section?: ProfileSection): void;
  onChannels?(): void;
  currentUserId: string;
  worldTime: number;
  onMessage(user: string): void;
  existingDm: ExistingDm;
};
export function People({
  refreshKey = 0,
  onEditProfile,
  onChannels,
  currentUserId,
  worldTime,
  onMessage,
  existingDm,
}: Props) {
  const [people, setPeople] = useState<User[]>();
  const [search, setSearch] = useState("");
  const [submittedSearch, setSubmittedSearch] = useState("");
  const [title, setTitle] = useState("");
  const [location, setLocation] = useState("");
  const [tab, setTab] = useState<DirectoryTab>(() => {
    const requested = new URLSearchParams(window.location.search).get("dtab");
    return requested === "external" || requested === "invitations"
      ? requested
      : "people";
  });
  useEffect(() => {
    // dtab only picks the opening tab; drop it so a later Directories visit starts at People.
    const url = new URL(window.location.href);
    if (!url.searchParams.has("dtab")) return;
    url.searchParams.delete("dtab");
    window.history.replaceState(window.history.state, "", url);
  }, []);
  const [inviting, setInviting] = useState(false);
  const [invitedNote, setInvitedNote] = useState("");
  const [kind, setKind] = useState("all");
  const [sort, setSort] = useState("recommended");
  const more = useRef<HTMLDetailsElement>(null);
  const [relevant, setRelevant] = useState(false);
  const selectedButton = useRef<HTMLButtonElement>(null);
  const returnFocus = useRef(false);
  const [selected, setSelected] = useState<string>();
  const [profile, setProfile] = useState<User>();
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setError("");
    loadPeople(controller.signal)
      .then(setPeople)
      .catch((reason: unknown) => {
        if (!controller.signal.aborted)
          setError(
            reason instanceof Error ? reason.message : "People unavailable.",
          );
      });
    return () => controller.abort();
  }, [attempt, refreshKey]);
  useEffect(() => {
    if (!selected) return;
    const controller = new AbortController();
    setProfile(undefined);
    setError("");
    loadProfile(selected, controller.signal)
      .then(setProfile)
      .catch((reason: unknown) => {
        if (!controller.signal.aborted)
          setError(
            reason instanceof Error ? reason.message : "Profile unavailable.",
          );
      });
    return () => controller.abort();
  }, [selected, attempt, refreshKey]);
  useEffect(() => {
    if (!selected && returnFocus.current) {
      selectedButton.current?.focus();
      returnFocus.current = false;
    }
  }, [selected]);
  function closeProfile() {
    returnFocus.current = true;
    setSelected(undefined);
    setError("");
  }
  const titles = [
    ...new Set(
      people
        ?.map((person) => person.profile?.title)
        .filter((value): value is string => !!value) ?? [],
    ),
  ].sort();
  // Slack's Location filter; the world records each member's time zone label.
  const locations = [
    ...new Set(
      people
        ?.filter((person) => !person.is_bot && !person.deleted)
        .map((person) => person.tz_label)
        .filter((value): value is string => !!value) ?? [],
    ),
  ].sort();
  const invitations = (people ?? [])
    .filter((person) => person.is_invited_user && !person.deleted)
    .sort((a, b) => (b.invited_at ?? 0) - (a.invited_at ?? 0));
  const visible = people
    ?.filter(
      (person) =>
        !person.is_bot &&
        (kind === "deactivated" ? person.deleted : !person.deleted) &&
        (!title || person.profile?.title === title) &&
        (!location || person.tz_label === location) &&
        (kind === "all" ||
          kind === "deactivated" ||
          (kind === "invited" && person.is_invited_user) ||
          (kind === "owners" && (person.is_owner || person.is_primary_owner)) ||
          (kind === "admins" && person.is_admin) ||
          (kind === "regular" &&
            !person.is_owner &&
            !person.is_primary_owner &&
            !person.is_admin &&
            !person.is_restricted &&
            !person.is_ultra_restricted &&
            !person.is_invited_user) ||
          (kind === "guests" &&
            (person.is_restricted || person.is_ultra_restricted))) &&
        `${person.name} ${person.real_name} ${person.profile?.display_name ?? ""} ${person.profile?.title ?? ""}`
          .toLowerCase()
          .includes(submittedSearch.trim().toLowerCase()),
    )
    .sort((a, b) => {
      if (relevant || sort === "recommended") return 0;
      const byName = (
        a.real_name ||
        a.profile?.display_name ||
        a.name
      ).localeCompare(
        b.real_name || b.profile?.display_name || b.name,
        undefined,
        { sensitivity: "base" },
      );
      return (
        (sort === "ascending" ? 1 : -1) * (byName || a.id.localeCompare(b.id))
      );
    });
  if (selected)
    return (
      <section
        className="people-view"
        onKeyDown={(event) => {
          if (event.key === "Escape") closeProfile();
        }}
      >
        <header className="profile-header">
          <button autoFocus aria-label="Back to people" onClick={closeProfile}>
            ←
          </button>
          <h1>Profile</h1>
        </header>
        {error ? (
          <div role="alert">
            {error}{" "}
            <button onClick={() => setAttempt((n) => n + 1)}>Retry</button>
          </div>
        ) : !profile ? (
          <p role="status">Loading profile…</p>
        ) : (
          <Profile
            user={profile}
            currentUserId={currentUserId}
            worldTime={worldTime}
            onMessage={onMessage}
            existingDm={existingDm}
            onEditProfile={onEditProfile}
          />
        )}
      </section>
    );
  return (
    <section className="people-view">
      <header>
        <h1>Directories</h1>
        <div className="directory-tabs" role="tablist" aria-label="Directories">
          {DIRECTORY_TABS.map(([id, label]) => (
            <button
              key={id}
              type="button"
              role="tab"
              className={tab === id ? "people-tab" : undefined}
              aria-selected={tab === id}
              aria-controls={id === "channels" ? undefined : `directory-${id}`}
              disabled={id === "channels" && !onChannels}
              onClick={() => (id === "channels" ? onChannels?.() : setTab(id))}
            >
              {label}
            </button>
          ))}
        </div>
      </header>
      {inviting ? (
        <InviteDialog
          onClose={() => setInviting(false)}
          onInvited={(invited) => {
            setInviting(false);
            setInvitedNote(
              invited.length === 1
                ? `Invitation sent to ${invited[0].profile?.email ?? invited[0].name}.`
                : `${invited.length} invitations sent.`,
            );
            setAttempt((n) => n + 1);
          }}
        />
      ) : null}
      {invitedNote ? (
        <p className="people-note" role="status">
          {invitedNote}
        </p>
      ) : null}
      {tab === "external" ? (
        <div
          id="directory-external"
          role="tabpanel"
          aria-label="External"
          className="people-empty"
        >
          <h2>No external people yet</h2>
          <p>
            People from other organizations you work with in Slack Connect
            channels will appear here.
          </p>
        </div>
      ) : tab === "invitations" ? (
        <div
          id="directory-invitations"
          role="tabpanel"
          aria-label="Invitations"
          className="directory-invitations"
        >
          <div className="people-search">
            <span>
              {invitations.length === 1
                ? "1 pending invitation"
                : `${invitations.length} pending invitations`}
            </span>
            <button type="button" onClick={() => setInviting(true)}>
              Invite People
            </button>
          </div>
          {!people ? (
            <p role="status">Loading invitations…</p>
          ) : invitations.length ? (
            <ul className="invitation-list" aria-label="Pending invitations">
              {invitations.map((person) => (
                <li key={person.id}>
                  <strong>{person.profile?.email || person.real_name}</strong>
                  <small>
                    Invited
                    {person.invited_by
                      ? ` by ${people.find((other) => other.id === person.invited_by)?.real_name ?? person.invited_by}`
                      : ""}
                    {person.invited_at
                      ? ` · ${formatShortDateTime(new Date(person.invited_at * 1000))}`
                      : ""}
                  </small>
                </li>
              ))}
            </ul>
          ) : (
            <p className="people-empty" role="status">
              No pending invitations.
            </p>
          )}
        </div>
      ) : (
        <div id="directory-people" role="tabpanel" aria-label="People">
          <form
            className="people-search"
            onSubmit={(event) => {
              event.preventDefault();
              setSubmittedSearch(search);
              setRelevant(Boolean(search.trim()));
            }}
          >
            <label>
              <span className="sr-only">Search people</span>
              <input
                type="search"
                placeholder="Search for people"
                value={search}
                onChange={(event) => {
                  setSearch(event.target.value);
                  if (!event.target.value) {
                    setSubmittedSearch("");
                    setRelevant(false);
                  }
                }}
              />
            </label>
            <button type="button" onClick={() => setInviting(true)}>
              Invite People
            </button>
          </form>
          <div
            className="people-filters"
            role="toolbar"
            aria-label="Filter people"
          >
            <label>
              <span className="sr-only">Title</span>
              <select
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                disabled={!titles.length}
              >
                <option value="">Title</option>
                {titles.map((item) => (
                  <option key={item}>{item}</option>
                ))}
              </select>
            </label>
            <label>
              <span className="sr-only">Location</span>
              <select
                value={location}
                onChange={(event) => setLocation(event.target.value)}
                disabled={!locations.length}
              >
                <option value="">Location</option>
                {locations.map((item) => (
                  <option key={item}>{item}</option>
                ))}
              </select>
            </label>
            <details
              className="people-more"
              ref={more}
              onKeyDown={(event) => {
                if (event.key === "Escape") {
                  event.preventDefault();
                  event.stopPropagation();
                  if (more.current) more.current.open = false;
                  more.current?.querySelector("summary")?.focus();
                }
              }}
            >
              <summary>More</summary>
              <div className="people-more-menu">
                <label>
                  Account type{" "}
                  <select
                    value={kind}
                    onChange={(event) => setKind(event.target.value)}
                  >
                    <option value="deactivated">Deactivated</option>
                    <option value="invited">Not on Slack</option>
                    <option value="all">Any account type</option>
                    <option value="owners">Owners</option>
                    <option value="admins">Admins</option>
                    <option value="regular">Regular members</option>
                    <option value="guests">Guests</option>
                  </select>
                </label>
                <Unavailable name="Celebration filter">Celebration</Unavailable>
                <Unavailable name="Organization filter">
                  Organization
                </Unavailable>
              </div>
            </details>
            <label className="people-sort">
              <span className="sr-only">Sort</span>
              <select
                value={relevant ? "relevant" : sort}
                onChange={(event) => {
                  setRelevant(event.target.value === "relevant");
                  if (event.target.value !== "relevant")
                    setSort(event.target.value);
                }}
              >
                {submittedSearch.trim() ? (
                  <option value="relevant">Most relevant</option>
                ) : null}
                <option value="recommended">Most recommended</option>
                <option value="ascending">A to Z</option>
                <option value="descending">Z to A</option>
              </select>
            </label>
          </div>
          {error ? (
            <div role="alert">
              {error}{" "}
              <button onClick={() => setAttempt((n) => n + 1)}>Retry</button>
            </div>
          ) : !people ? (
            <p role="status">Loading people…</p>
          ) : visible?.length ? (
            <div className="people-grid">
              {visible.map((person) => (
                <button
                  className="person-card"
                  key={person.id}
                  ref={(node) => {
                    if (
                      node &&
                      returnFocus.current &&
                      person.id === selectedButton.current?.dataset.personId
                    )
                      selectedButton.current = node;
                  }}
                  data-person-id={person.id}
                  onClick={(event) => {
                    selectedButton.current = event.currentTarget;
                    setSelected(person.id);
                  }}
                >
                  <span className="person-avatar" aria-hidden="true">
                    {person.real_name.slice(0, 1)}
                  </span>
                  <strong>
                    {person.real_name}
                    {person.profile?.status_emoji ? (
                      <span
                        className="status-emoji"
                        title={person.profile.status_text}
                      >
                        {statusGlyph(person.profile.status_emoji)}
                      </span>
                    ) : null}
                  </strong>
                  {person.id === currentUserId ? (
                    <small>That’s you!</small>
                  ) : null}
                  {person.is_invited_user ? (
                    <small>Invited member</small>
                  ) : null}
                  {person.profile?.title ? (
                    <small>{person.profile.title}</small>
                  ) : null}
                </button>
              ))}
            </div>
          ) : (
            <p className="people-empty" role="status">
              No people found.
            </p>
          )}
        </div>
      )}
    </section>
  );
}

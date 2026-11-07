import { useEffect, useRef, useState } from "react";
import { loadPeople, loadProfile, type User } from "./api";
import { Profile, type ExistingDm } from "./Profile";
import { Unavailable } from "./icons";

type Props = {
  currentUserId: string;
  worldTime: number;
  onMessage(user: string): void;
  existingDm: ExistingDm;
};
export function People({
  currentUserId,
  worldTime,
  onMessage,
  existingDm,
}: Props) {
  const [people, setPeople] = useState<User[]>();
  const [search, setSearch] = useState("");
  const [submittedSearch, setSubmittedSearch] = useState("");
  const [title, setTitle] = useState("");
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
  }, [attempt]);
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
  }, [selected, attempt]);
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
  const visible = people
    ?.filter(
      (person) =>
        !person.is_bot &&
        (kind === "deactivated" ? person.deleted : !person.deleted) &&
        (!title || person.profile?.title === title) &&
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
          />
        )}
      </section>
    );
  return (
    <section className="people-view">
      <header>
        <h1>Directories</h1>
        <div className="directory-tabs">
          <div className="people-tab">People</div>
          <Unavailable name="Channels directory">Channels</Unavailable>
          <Unavailable name="User groups directory">User groups</Unavailable>
          <Unavailable name="External directory">External</Unavailable>
          <Unavailable name="Invitations directory">Invitations</Unavailable>
        </div>
      </header>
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
        <button
          type="button"
          disabled
          title="Workspace invitations are unavailable"
        >
          Invite people unavailable
        </button>
      </form>
      <div className="people-filters" role="toolbar" aria-label="Filter people">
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
        <Unavailable name="Location">Location</Unavailable>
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
            <Unavailable name="Organization filter">Organization</Unavailable>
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
              <strong>{person.real_name}</strong>
              {person.id === currentUserId ? <small>That’s you!</small> : null}
              {person.is_invited_user ? <small>Invited member</small> : null}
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
    </section>
  );
}

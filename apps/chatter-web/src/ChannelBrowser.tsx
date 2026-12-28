import { useState, type MouseEvent } from "react";
import type { Channel } from "./api";

type Filter = "all" | "public" | "private" | "archived" | "external";
type Joined = "all" | "joined" | "other";
type Sort =
  | "recommended"
  | "newest"
  | "oldest"
  | "most"
  | "fewest"
  | "az"
  | "za";

const SORTS: Record<Sort, (a: Channel, b: Channel) => number> = {
  recommended: (a, b) =>
    Number(b.is_member) - Number(a.is_member) ||
    b.num_members - a.num_members ||
    a.name.localeCompare(b.name),
  newest: (a, b) => (b.created ?? 0) - (a.created ?? 0),
  oldest: (a, b) => (a.created ?? 0) - (b.created ?? 0),
  most: (a, b) => b.num_members - a.num_members,
  fewest: (a, b) => a.num_members - b.num_members,
  az: (a, b) => a.name.localeCompare(b.name),
  za: (a, b) => b.name.localeCompare(a.name),
};

/** Browse channels list: type filter, sort, and per-row Join/View/Leave. */
export function ChannelBrowser({
  channels,
  search,
  onOpen,
  onManage,
}: {
  channels: Channel[];
  search: string;
  onOpen(event: MouseEvent<HTMLAnchorElement>, channel: Channel): void;
  onManage(method: string, args: Record<string, unknown>): Promise<boolean>;
}) {
  const [filter, setFilter] = useState<Filter>("all");
  const [joined, setJoined] = useState<Joined>("all");
  const [sort, setSort] = useState<Sort>("recommended");
  const query = search.toLowerCase();
  const rows = channels
    .filter(
      (c) =>
        !c.is_im &&
        !c.is_mpim &&
        filter !== "external" &&
        (joined === "all" || c.is_member === (joined === "joined")) &&
        (filter === "archived"
          ? c.is_archived
          : !c.is_archived &&
            (filter === "all" || c.is_private === (filter === "private"))) &&
        c.name.toLowerCase().includes(query),
    )
    .sort(SORTS[sort]);
  return (
    <>
      <div className="channel-browser-filters">
        <label>
          <span className="sr-only">Filter channels</span>
          <select
            aria-label="Filter channels"
            value={joined}
            onChange={(e) => setJoined(e.target.value as Joined)}
          >
            <option value="all">All channels</option>
            <option value="joined">Channels you've joined</option>
            <option value="other">Other channels</option>
          </select>
        </label>
        <label>
          <span className="sr-only">Filter by channel type</span>
          <select
            aria-label="Filter by channel type"
            value={filter}
            onChange={(e) => setFilter(e.target.value as Filter)}
          >
            <option value="all">Any channel type</option>
            <option value="public">Public</option>
            <option value="private">Private</option>
            <option value="archived">Archived</option>
            <option value="external">External</option>
          </select>
        </label>
        <label>
          Sort{" "}
          <select
            value={sort}
            onChange={(e) => setSort(e.target.value as Sort)}
          >
            <option value="recommended">Most recommended</option>
            <option value="az">A to Z</option>
            <option value="za">Z to A</option>
            <option value="newest">Newest channel</option>
            <option value="oldest">Oldest channel</option>
            <option value="most">Most members</option>
            <option value="fewest">Fewest members</option>
          </select>
        </label>
      </div>
      <nav className="channel-directory" aria-label="Browse channels">
        {rows.length === 0 ? (
          <p className="channel-browser-empty">No channels match.</p>
        ) : null}
        {rows.map((c) => (
          <div className="channel-browser-row" key={c.id}>
            <a
              href={`?channel=${encodeURIComponent(c.id)}`}
              onClick={(e) => onOpen(e, c)}
            >
              {c.is_private ? "🔒" : "#"} {c.name}
              <small>
                {c.is_member ? "Joined · " : ""}
                {c.num_members} {c.num_members === 1 ? "member" : "members"}
                {c.is_archived ? " · Archived" : ""}
                {c.purpose?.value ? ` · ${c.purpose.value}` : ""}
              </small>
            </a>
            <div className="channel-browser-actions">
              <button
                type="button"
                onClick={(e) =>
                  onOpen(e as unknown as MouseEvent<HTMLAnchorElement>, c)
                }
              >
                View
              </button>
              {c.is_archived ? null : c.is_member ? (
                c.name === "general" ? null : (
                  <button
                    type="button"
                    onClick={() => void onManage("leave", { channel: c.id })}
                  >
                    Leave
                  </button>
                )
              ) : (
                <button
                  type="button"
                  className="primary"
                  onClick={() => void onManage("join", { channel: c.id })}
                >
                  Join
                </button>
              )}
            </div>
          </div>
        ))}
      </nav>
    </>
  );
}

import { useState } from "react";
import type { User } from "./api";
import { Icon, Unavailable } from "./icons";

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
}: {
  user: User;
  currentUserId: string;
  worldTime: number;
  onMessage(id: string): void;
  existingDm: ExistingDm;
}) {
  const profile = user.profile;
  const [copy, setCopy] = useState<"copied" | "failed">();
  const conversations = existingDm(user.id);
  const localDate = new Date((worldTime + (user.tz_offset ?? 0)) * 1000);
  const localTime =
    user.tz_offset !== undefined && Number.isFinite(localDate.getTime())
      ? new Intl.DateTimeFormat("en-US", {
          hour: "numeric",
          minute: "2-digit",
          timeZone: "UTC",
        }).format(localDate)
      : undefined;
  return (
    <div className="profile-content">
      <div className="profile-avatar" aria-hidden="true">
        {user.real_name.slice(0, 1)}
      </div>
      <h2>{user.real_name}</h2>
      {user.is_invited_user ? <p>Invited member</p> : null}
      {profile?.title ? <p>{profile.title}</p> : null}
      {profile?.status_text ? (
        <p>
          {profile.status_emoji} {profile.status_text}
        </p>
      ) : null}
      {localTime ? (
        <p className="profile-local-time" title={user.tz_label}>
          <Icon name="clock" /> {localTime} local time
        </p>
      ) : null}
      <div className="profile-actions">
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
        <Unavailable name="VIP">VIP</Unavailable>
        <Unavailable name="More profile actions">
          <Icon name="more" />
        </Unavailable>
      </div>
      {profile?.email || profile?.phone ? (
        <section className="profile-contact">
          <h3>Contact information</h3>
          {profile.email ? (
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
          {profile.phone ? (
            <p>
              <strong>Phone</strong>
              <br />
              {profile.phone}
            </p>
          ) : null}
        </section>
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

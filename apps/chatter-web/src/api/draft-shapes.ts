// Drafts and scheduled messages as the server sends them, and the errors that carry a newer copy.
import {
  type MessageLink,
  messageLink,
  sameMessageLink,
} from "./message-shapes";
import { ApiRejection, array, boolean, number, object, string } from "./values";
import { type RichBlocks, parseBlocks, sameBlocks } from "../rich-text";

export type SavedDraft = {
  channel: string;
  thread_ts: string;
  text: string;
  blocks: RichBlocks | null;
  revision: number;
  /** World-clock microseconds of the last content save; 0 when unknown. */
  updated_us?: number;
};

export type ComposeDraft = {
  id: string;
  users: string[];
  channel: string;
  name: string;
  expected_name: string;
  text: string;
  blocks: RichBlocks | null;
  revision: number;
  deleted: boolean;
  message_link?: MessageLink | null;
  scheduled_id?: string | null;
  scheduled_revision?: number | null;
  thread_ts?: string;
  /** World-clock microseconds of the last content save; 0 when unknown. */
  updated_us?: number;
};

function updatedUs(value: unknown) {
  return typeof value === "number" && Number.isSafeInteger(value) && value > 0
    ? value
    : 0;
}

export function sameComposeContent(a: ComposeDraft, b: ComposeDraft) {
  return (
    a.id === b.id &&
    a.channel === b.channel &&
    a.name === b.name &&
    a.expected_name === b.expected_name &&
    a.text === b.text &&
    a.deleted === b.deleted &&
    a.users.join(",") === b.users.join(",") &&
    sameMessageLink(a.message_link, b.message_link) &&
    sameBlocks(a.blocks, b.blocks)
  );
}

export class ComposeDraftConflict extends ApiRejection {
  constructor(public draft: ComposeDraft) {
    super("compose_draft_conflict");
  }
}

export function composeDraft(value: unknown): ComposeDraft {
  const row = object(value);
  const users = array(row.users).map(string);
  const id = string(row.id);
  if (
    !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(
      id,
    ) ||
    new Set(users).size !== users.length ||
    users.length > 8 ||
    typeof row.revision !== "number" ||
    !Number.isSafeInteger(row.revision) ||
    row.revision < 0
  )
    throw new Error("Invalid new message draft.");
  return {
    id,
    users,
    channel: string(row.channel),
    name: string(row.name),
    expected_name: string(row.expected_name),
    text: string(row.text),
    blocks: parseBlocks(row.blocks),
    revision: row.revision,
    deleted: boolean(row.deleted),
    message_link:
      row.message_link == null ? null : messageLink(row.message_link),
    scheduled_id: row.scheduled_id == null ? null : string(row.scheduled_id),
    scheduled_revision:
      row.scheduled_revision == null ? null : number(row.scheduled_revision),
    thread_ts: row.thread_ts == null ? "" : string(row.thread_ts),
    updated_us: updatedUs(row.updated_us),
  };
}

export class DraftConflict extends ApiRejection {
  constructor(public draft: SavedDraft) {
    super("draft_conflict");
  }
}

export function savedDraft(value: unknown): SavedDraft {
  const row = object(value);
  const channel = string(row.channel);
  const thread_ts = string(row.thread_ts);
  if (
    !channel ||
    (thread_ts !== "" && !/^[0-9]+\.[0-9]{6}$/.test(thread_ts)) ||
    typeof row.revision !== "number" ||
    !Number.isSafeInteger(row.revision) ||
    row.revision < 0
  )
    throw new Error("Invalid saved draft.");
  return {
    channel,
    thread_ts,
    text: string(row.text),
    blocks: parseBlocks(row.blocks),
    revision: row.revision,
    updated_us: updatedUs(row.updated_us),
  };
}

export type ScheduledItem = {
  id: string;
  scheduled_message_id: string;
  user_id: string;
  channel_id: string;
  thread_ts: string | null;
  text: string;
  blocks: RichBlocks | null;
  author_text: string | null;
  post_at: number;
  date_created: number;
  revision: number;
  status: string;
  destination_available?: boolean;
  message_link?: MessageLink | null;
};

export class ScheduledConflict extends ApiRejection {
  constructor(public scheduled: ScheduledItem) {
    super("scheduled_conflict");
  }
}

export function scheduledItem(value: unknown): ScheduledItem {
  const row = object(value);
  return {
    id: string(row.id),
    scheduled_message_id: string(row.scheduled_message_id),
    user_id: string(row.user_id),
    channel_id: string(row.channel_id),
    thread_ts: row.thread_ts === null ? null : string(row.thread_ts),
    text: string(row.text),
    blocks: parseBlocks(row.blocks),
    author_text: row.author_text === null ? null : string(row.author_text),
    post_at: number(row.post_at),
    date_created: number(row.date_created),
    revision: number(row.revision),
    status: string(row.status),
    message_link:
      row.message_link == null ? null : messageLink(row.message_link),
    destination_available:
      row.destination_available === undefined
        ? undefined
        : boolean(row.destination_available),
  };
}

// Scheduled messages.
import { jsonPost, request } from "./client";
import {
  type ComposeDraft,
  type SavedDraft,
  composeDraft,
  savedDraft,
  scheduledItem,
} from "./draft-shapes";
import { message } from "./message-shapes";
import { ApiRejection, array, number, object, string } from "./values";

export function isInvalidScheduleTime(reason: unknown) {
  return reason instanceof ApiRejection && reason.message === "invalid_time";
}

export type ScheduleClock = {
  world_time: number;
  recent_custom_time?: number | null;
  timezone: { name: string; label: string; offset: number };
};

export async function loadScheduled(signal?: AbortSignal) {
  const body = await request("/ui/scheduled", { signal });
  if (body.ok !== true) throw new Error("Invalid scheduled response.");
  const timezone = object(body.timezone);
  return {
    messages: array(body.messages).map(scheduledItem),
    world_time: number(body.world_time),
    recent_custom_time:
      body.recent_custom_time == null ? null : number(body.recent_custom_time),
    timezone: {
      name: string(timezone.name),
      label: string(timezone.label),
      offset: number(timezone.offset),
    },
  };
}

async function scheduleRequest(path: string, payload: object) {
  const body = await jsonPost(path, payload);
  if (body.ok !== true) throw new Error("Invalid scheduling response.");
  return body;
}

export type ScheduleDate = {
  date: string;
  time: string;
  remember_time?: boolean;
};

export async function scheduleDraft(draft: SavedDraft, when: ScheduleDate) {
  const body = await scheduleRequest("/ui/draft-schedule", {
    channel: draft.channel,
    ...(draft.thread_ts ? { thread_ts: draft.thread_ts } : {}),
    revision: draft.revision,
    ...when,
  });
  const cleared = savedDraft(body.draft);
  if (
    cleared.channel !== draft.channel ||
    cleared.thread_ts !== draft.thread_ts ||
    cleared.revision !== draft.revision + 1 ||
    cleared.text ||
    cleared.blocks !== null
  )
    throw new Error("Draft schedule not confirmed.");
  const scheduled = scheduledItem(body.scheduled);
  if (
    scheduled.channel_id !== draft.channel ||
    (scheduled.thread_ts ?? "") !== draft.thread_ts
  )
    throw new Error("Scheduled destination not confirmed.");
  return { scheduled, draft: cleared };
}

export async function scheduleComposeDraft(
  draft: ComposeDraft,
  when: ScheduleDate,
) {
  const body = await scheduleRequest("/ui/compose-draft-schedule", {
    id: draft.id,
    revision: draft.revision,
    ...when,
  });
  const cleared = composeDraft(body.draft);
  if (
    cleared.id !== draft.id ||
    cleared.revision !== draft.revision + 1 ||
    !cleared.deleted
  )
    throw new Error("New message schedule not confirmed.");
  const scheduled = scheduledItem(body.scheduled);
  const channel = string(body.channel);
  if (
    scheduled.channel_id !== channel ||
    (draft.channel && draft.channel !== channel)
  )
    throw new Error("Scheduled destination not confirmed.");
  return { scheduled, draft: cleared, channel };
}

export async function editScheduled(id: string, revision: number) {
  const body = await scheduleRequest("/ui/scheduled-edit", { id, revision });
  const scheduled = scheduledItem(body.scheduled);
  const draft = composeDraft(body.draft);
  if (scheduled.id !== id || draft.id !== id || draft.scheduled_id !== id)
    throw new Error("Scheduled edit not confirmed.");
  return { scheduled, draft };
}

export async function updateScheduled(
  id: string,
  revision: number,
  draft_revision: number,
) {
  const body = await scheduleRequest("/ui/scheduled-update", {
    id,
    revision,
    draft_revision,
  });
  const scheduled = scheduledItem(body.scheduled);
  const draft = composeDraft(body.draft);
  if (scheduled.id !== id || draft.id !== id)
    throw new Error("Scheduled update not confirmed.");
  return { scheduled, draft };
}

export async function rescheduleScheduled(
  id: string,
  revision: number,
  when: ScheduleDate,
) {
  const body = await scheduleRequest("/ui/scheduled-reschedule", {
    id,
    revision,
    ...when,
  });
  const scheduled = scheduledItem(body.scheduled);
  if (scheduled.id !== id) throw new Error("Reschedule not confirmed.");
  return scheduled;
}

export async function sendScheduled(
  id: string,
  revision: number,
  draft_revision?: number,
) {
  const body = await scheduleRequest("/ui/scheduled-send", {
    id,
    revision,
    ...(draft_revision === undefined ? {} : { draft_revision }),
  });
  const posted = message(body.message);
  if (posted.deleted || body.ts !== posted.ts)
    throw new Error("Scheduled send not confirmed.");
  return {
    channel: string(body.channel),
    ts: string(body.ts),
    message: posted,
    ...(body.draft === undefined ? {} : { draft: composeDraft(body.draft) }),
  };
}

export async function cancelScheduled(
  id: string,
  revision: number,
  draft_revision?: number,
) {
  const body = await scheduleRequest("/ui/scheduled-cancel", {
    id,
    revision,
    ...(draft_revision === undefined ? {} : { draft_revision }),
  });
  const draft = composeDraft(body.draft);
  if (draft.id !== id) throw new Error("Schedule cancellation not confirmed.");
  return draft;
}

export async function deleteScheduled(id: string, revision: number) {
  await scheduleRequest("/ui/scheduled-delete", { id, revision });
}

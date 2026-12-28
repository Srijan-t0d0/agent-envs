// Sends requests and turns refusals into errors.
import {
  ComposeDraftConflict,
  DraftConflict,
  ScheduledConflict,
  composeDraft,
  savedDraft,
  scheduledItem,
} from "./draft-shapes";
import { ApiRejection, type ObjectValue, object, string } from "./values";

export async function request(
  path: string,
  options?: RequestInit,
): Promise<ObjectValue> {
  const response = await fetch(path, options);
  if (!response.ok)
    throw new Error(
      `The server could not complete the request (${response.status}).`,
    );
  const body = object(await response.json());
  if (body.ok === false) {
    const error = string(body.error).trim() || "The server returned an error.";
    if (error === "draft_conflict") {
      const draft = object(body.draft);
      if (typeof draft.id === "string")
        throw new ComposeDraftConflict(composeDraft(draft));
      throw new DraftConflict(savedDraft(draft));
    }
    if (error === "scheduled_conflict")
      throw new ScheduledConflict(scheduledItem(body.scheduled));
    const details = Array.isArray(body.errors)
      ? body.errors
          .map((value) => {
            const row = object(value);
            return `${string(row.user)}: ${string(row.error)}`;
          })
          .join(", ")
      : "";
    throw new ApiRejection(details ? `${error} (${details})` : error);
  }
  if (path.startsWith("/api/") && body.ok !== true)
    throw new Error("Invalid API response.");
  return body;
}

export function jsonPost(path: string, body: object) {
  return request(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export async function tolerate(action: Promise<unknown>, harmless: string) {
  try {
    await action;
  } catch (reason) {
    if (!(reason instanceof ApiRejection && reason.message === harmless))
      throw reason;
  }
}

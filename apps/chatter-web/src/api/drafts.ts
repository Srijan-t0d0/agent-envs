// Saved drafts: one per conversation or thread, and new messages that have no conversation yet.
import { jsonPost, request } from "./client";
import {
  type ComposeDraft,
  type SavedDraft,
  composeDraft,
  sameComposeContent,
  savedDraft,
} from "./draft-shapes";
import { message } from "./message-shapes";
import { array, string } from "./values";
import { sameBlocks } from "../rich-text";

export async function loadComposeDrafts(signal?: AbortSignal) {
  const body = await request("/ui/compose-drafts", { signal });
  if (body.ok !== true) throw new Error("Invalid new message drafts response.");
  const drafts = array(body.drafts).map(composeDraft);
  if (new Set(drafts.map((draft) => draft.id)).size !== drafts.length)
    throw new Error("Duplicate new message drafts.");
  return drafts;
}

export async function loadComposeDraft(id: string) {
  const body = await request(
    `/ui/compose-draft?${new URLSearchParams({ id })}`,
  );
  if (body.ok !== true) throw new Error("Invalid new message draft response.");
  const draft = composeDraft(body.draft);
  if (draft.id !== id) throw new Error("New message draft target changed.");
  return draft;
}

export async function saveComposeDraft(
  draft: ComposeDraft,
  removeLinkPreview = false,
) {
  const payload = {
    ...draft,
    ...(removeLinkPreview ? { remove_link_preview: true } : {}),
  };
  delete payload.message_link;
  const body = await jsonPost("/ui/compose-draft", payload);
  if (body.ok !== true) throw new Error("Invalid new message draft response.");
  const saved = composeDraft(body.draft);
  if (
    saved.id !== draft.id ||
    saved.revision !== draft.revision + 1 ||
    !sameComposeContent(saved, draft)
  )
    throw new Error("New message draft save not confirmed.");
  return saved;
}

export async function sendComposeDraft(draft: ComposeDraft) {
  const payload = { ...draft };
  delete payload.message_link;
  const body = await jsonPost("/ui/compose-send", payload);
  if (body.ok !== true) throw new Error("Invalid new message send response.");
  const posted = message(body.message);
  const cleared = composeDraft(body.draft);
  const channel = string(body.channel);
  if (
    posted.deleted ||
    (draft.blocks?.length
      ? !sameBlocks(posted.blocks, draft.blocks)
      : posted.text !== draft.text) ||
    body.ts !== posted.ts ||
    !channel ||
    (draft.channel && channel !== draft.channel) ||
    cleared.id !== draft.id ||
    cleared.revision !== draft.revision + 1 ||
    !cleared.deleted ||
    cleared.text !== "" ||
    cleared.blocks !== null
  )
    throw new Error("New message send not confirmed.");
  return { channel, posted, draft: cleared };
}

export async function loadDrafts(signal?: AbortSignal): Promise<SavedDraft[]> {
  const body = await request("/ui/drafts", { signal });
  if (body.ok !== true) throw new Error("Invalid draft response.");
  const drafts = array(body.drafts).map(savedDraft);
  if (
    new Set(
      drafts.map((draft) => JSON.stringify([draft.channel, draft.thread_ts])),
    ).size !== drafts.length
  )
    throw new Error("Duplicate saved drafts.");
  return drafts;
}

export async function loadDraft(channel: string, thread_ts = "") {
  const query = new URLSearchParams({ channel, thread_ts });
  const body = await request(`/ui/draft?${query}`);
  if (body.ok !== true) throw new Error("Invalid draft response.");
  const draft = savedDraft(body.draft);
  if (draft.channel !== channel || draft.thread_ts !== thread_ts)
    throw new Error("Draft target changed.");
  return draft;
}

export async function saveDraft(draft: SavedDraft): Promise<SavedDraft> {
  const body = await jsonPost("/ui/draft", draft);
  if (body.ok !== true) throw new Error("Invalid draft response.");
  const saved = savedDraft(body.draft);
  if (
    saved.channel !== draft.channel ||
    saved.thread_ts !== draft.thread_ts ||
    saved.text !== draft.text ||
    !sameBlocks(saved.blocks, draft.blocks) ||
    saved.revision !== draft.revision + 1
  )
    throw new Error("Draft save could not be confirmed.");
  return saved;
}

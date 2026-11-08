import { useEffect, useRef, useState } from "react";
import {
  ComposeDraftConflict,
  isInvalidScheduleTime,
  loadComposeDraft,
  loadComposeDrafts,
  saveComposeDraft,
  sendComposeDraft,
  sameComposeContent,
  scheduleComposeDraft,
  editScheduled,
  updateScheduled,
  sendScheduled,
  cancelScheduled,
  type ComposeDraft,
} from "./api";

import { hasRichContent } from "./rich-text";

type Entry = {
  saved: ComposeDraft;
  current: ComposeDraft;
  generation: number;
  saving?: Promise<void>;
  consuming?: boolean;
  error: string;
  sendError?: boolean;
};
function blank(id: string): ComposeDraft {
  return {
    id,
    users: [],
    channel: "",
    name: "",
    expected_name: "",
    text: "",
    blocks: null,
    revision: 0,
    deleted: false,
  };
}
export function useComposeDrafts(initialId?: string) {
  const entries = useRef(new Map<string, Entry>());
  const initial = useRef(initialId);
  const alive = useRef(true);
  const [, render] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [refreshError, setRefreshError] = useState("");
  const [attempt, retry] = useState(0);
  function changed() {
    if (alive.current) render((n) => n + 1);
  }
  function get(id: string): Entry {
    let value = entries.current.get(id);
    if (!value) {
      value = {
        saved: blank(id),
        current: blank(id),
        generation: 0,
        error: "",
      };
      entries.current.set(id, value);
    }
    return value;
  }
  useEffect(() => {
    alive.current = true;
    const abort = new AbortController();
    setLoading(true);
    setLoadError("");
    void (async () => {
      const drafts = await loadComposeDrafts(abort.signal);
      if (
        initial.current &&
        !drafts.some((draft) => draft.id === initial.current)
      )
        drafts.push(await loadComposeDraft(initial.current));
      if (abort.signal.aborted) return;
      for (const saved of drafts)
        entries.current.set(saved.id, {
          saved,
          current: { ...saved },
          generation: 0,
          error: "",
        });
      setLoading(false);
      changed();
    })().catch(() => {
      if (!abort.signal.aborted) {
        setLoadError(
          "Could not load new message drafts. Retry before composing.",
        );
        setLoading(false);
      }
    });
    return () => {
      alive.current = false;
      abort.abort();
    };
  }, [attempt]);
  async function refresh() {
    const before = new Map(
      [...entries.current].map(([id, value]) => [id, { ...value }]),
    );
    try {
      const drafts = await loadComposeDrafts();
      if (!alive.current) return;
      for (const saved of drafts) {
        const current = entries.current.get(saved.id);
        const previous = before.get(saved.id);
        if (
          current &&
          (!previous ||
            previous.current !== current.current ||
            previous.saved !== current.saved ||
            previous.error !== current.error ||
            previous.sendError !== current.sendError)
        )
          continue;
        const value = get(saved.id);
        if (
          value.saving ||
          value.consuming ||
          saved.revision < value.saved.revision ||
          !sameComposeContent(value.current, value.saved)
        )
          continue;
        value.saved = saved;
        value.current = { ...saved };
        value.generation++;
        value.error = "";
        value.sendError = false;
      }
      setRefreshError("");
      changed();
    } catch (reason) {
      if (alive.current)
        setRefreshError(
          "Could not refresh new message drafts. Retry before continuing; your local drafts are kept.",
        );
      throw reason;
    }
  }
  async function flush(id: string): Promise<ComposeDraft> {
    const value = get(id);
    if (value.saving) await value.saving;
    if (value.error) throw new Error(value.error);
    if (
      sameComposeContent(value.current, value.saved) ||
      (!hasRichContent(value.current.text, value.current.blocks) &&
        !value.current.users.length &&
        !value.current.channel &&
        !value.current.name &&
        !value.current.deleted &&
        value.saved.revision === 0)
    )
      return { ...value.current, revision: value.saved.revision };
    const work = (async () => {
      try {
        while (!sameComposeContent(value.current, value.saved)) {
          value.saved = await saveComposeDraft({
            ...value.current,
            revision: value.saved.revision,
          });
          value.current = { ...value.current, revision: value.saved.revision };
          changed();
        }
      } catch (reason) {
        value.sendError = false;
        value.error =
          reason instanceof ComposeDraftConflict
            ? "This new message draft changed in another session. Your version is kept; choose which draft to use."
            : "New message draft save not confirmed. Your version is kept here; check the saved draft before leaving or retrying.";
        changed();
        throw reason;
      }
    })();
    value.saving = work;
    changed();
    try {
      await work;
    } finally {
      value.saving = undefined;
      changed();
    }
    return { ...value.saved };
  }
  function change(
    id: string,
    patch: Partial<Omit<ComposeDraft, "id" | "revision">>,
  ) {
    const value = get(id);
    value.current = { ...value.current, ...patch };
    value.generation++;
    changed();
    if (!loading && !loadError) void flush(id).catch(() => {});
  }
  async function recover(id: string, replace = false) {
    const value = get(id);
    if (value.saving) return;
    const generation = value.generation;
    try {
      const saved = await loadComposeDraft(id);
      value.saved = saved;
      if (!replace && generation !== value.generation) {
        value.error =
          "You edited while recovering. Your newer version is kept; choose which draft to use again.";
        changed();
        return;
      }
      if (!replace) {
        value.current = { ...saved };
        value.generation++;
      }
      value.error = "";
      value.sendError = false;
      changed();
      if (replace) await flush(id);
    } catch {
      value.error =
        "Could not recover new message draft. Your local version is kept.";
      changed();
    }
  }
  async function send(id: string, expected: ComposeDraft) {
    const value = get(id);
    if (value.consuming) throw new Error("Draft action already in progress.");
    value.consuming = true;
    try {
      const submitted = await flush(id);
      if (submitted.scheduled_id)
        throw new Error(
          "Scheduled edits must be sent from the scheduled message.",
        );
      if (!sameComposeContent(submitted, expected))
        throw new Error("Recipients or message changed before sending.");
      const generation = value.generation;
      const posted = sendComposeDraft(submitted);
      const work = posted
        .then((result) => {
          value.saved = result.draft;
          if (generation === value.generation)
            value.current = { ...result.draft };
          else
            value.current = {
              ...value.current,
              revision: result.draft.revision,
            };
          changed();
        })
        .catch((reason: unknown) => {
          value.sendError = true;
          value.error =
            "Send not confirmed. Your new message draft is kept locally; check history before sending again or replacing its saved version.";
          changed();
          throw reason;
        });
      value.saving = work;
      changed();
      try {
        await work;
        return await posted;
      } finally {
        value.saving = undefined;
        changed();
      }
    } finally {
      value.consuming = false;
    }
  }
  async function adoptScheduled(id: string, revision: number) {
    const value = get(id);
    if (value.consuming) throw new Error("Draft action already in progress.");
    value.consuming = true;
    try {
      const recoverTombstone =
        Boolean(value.error) &&
        !value.saving &&
        value.current.deleted &&
        value.saved.deleted &&
        value.saved.revision > 0 &&
        value.current.revision === value.saved.revision &&
        value.current.text === "" &&
        value.current.blocks === null &&
        sameComposeContent(value.current, value.saved) &&
        value.current.scheduled_id === value.saved.scheduled_id &&
        value.current.scheduled_revision === value.saved.scheduled_revision &&
        value.current.thread_ts === value.saved.thread_ts;
      if (!recoverTombstone) await flush(id);
      const generation = value.generation;
      const prepared = editScheduled(id, revision);
      const work = prepared
        .then(({ draft }) => {
          if (draft.id !== id || draft.scheduled_id !== id)
            throw new Error("Scheduled working copy could not be confirmed.");
          value.saved = draft;
          value.error = "";
          value.sendError = false;
          value.current =
            generation === value.generation
              ? { ...draft }
              : {
                  ...value.current,
                  revision: draft.revision,
                  scheduled_id: draft.scheduled_id,
                  scheduled_revision: draft.scheduled_revision,
                  thread_ts: draft.thread_ts,
                };
          changed();
        })
        .catch((reason: unknown) => {
          value.error =
            "Scheduled edit not confirmed. Your text is kept; reload Scheduled before trying again.";
          changed();
          throw reason;
        });
      value.saving = work;
      changed();
      try {
        await work;
        return await prepared;
      } finally {
        value.saving = undefined;
        changed();
      }
    } finally {
      value.consuming = false;
    }
  }
  async function consume(
    id: string,
    expected: ComposeDraft,
    operation: "schedule" | "update" | "send" | "cancel",
    when?: { date: string; time: string },
  ) {
    const value = get(id);
    if (value.consuming) throw new Error("Draft action already in progress.");
    value.consuming = true;
    try {
      const submitted = await flush(id);
      if (
        !sameComposeContent(submitted, expected) ||
        (submitted.scheduled_id ?? null) !== (expected.scheduled_id ?? null) ||
        (submitted.scheduled_revision ?? null) !==
          (expected.scheduled_revision ?? null)
      )
        throw new Error("Recipients or message changed before continuing.");
      const generation = value.generation;
      let request: Promise<{ draft?: ComposeDraft }>;
      if (operation === "schedule") {
        if (submitted.scheduled_id || !when)
          throw new Error("Invalid scheduling request.");
        request = scheduleComposeDraft(submitted, when);
      } else {
        if (!submitted.scheduled_id || submitted.scheduled_revision == null)
          throw new Error("Scheduled working copy unavailable.");
        const queueId = submitted.scheduled_id;
        const revision = submitted.scheduled_revision;
        request =
          operation === "update"
            ? updateScheduled(queueId, revision, submitted.revision)
            : operation === "send"
              ? sendScheduled(queueId, revision, submitted.revision)
              : cancelScheduled(queueId, revision, submitted.revision).then(
                  (draft) => ({ draft }),
                );
      }
      const work = request
        .then((result) => {
          if (!result.draft || result.draft.id !== id)
            throw new Error("Working copy result not confirmed.");
          value.saved = result.draft;
          value.current =
            generation === value.generation
              ? { ...result.draft }
              : {
                  ...value.current,
                  revision: result.draft.revision,
                  scheduled_id: result.draft.scheduled_id,
                  scheduled_revision: result.draft.scheduled_revision,
                  thread_ts: result.draft.thread_ts,
                };
          changed();
        })
        .catch((reason: unknown) => {
          if (operation !== "schedule" || !isInvalidScheduleTime(reason)) {
            value.sendError = true;
            value.error =
              "Scheduled action not confirmed. Your text is kept; check Scheduled before trying again.";
            changed();
          }
          throw reason;
        });
      value.saving = work;
      changed();
      try {
        await work;
        return await request;
      } finally {
        value.saving = undefined;
        changed();
      }
    } finally {
      value.consuming = false;
    }
  }
  async function cancelRow(id: string, revision: number) {
    const existing = entries.current.get(id);
    if (existing?.consuming)
      throw new Error("Draft action already in progress.");
    if (existing) existing.consuming = true;
    try {
      const submitted = existing ? await flush(id) : undefined;
      const generation = existing?.generation;
      const promise = cancelScheduled(
        id,
        revision,
        submitted?.scheduled_id === id && !submitted.deleted
          ? submitted.revision
          : undefined,
      );
      if (!existing) {
        const draft = await promise;
        entries.current.set(id, {
          saved: draft,
          current: { ...draft },
          generation: 0,
          error: "",
        });
        changed();
        return draft;
      }
      const work = promise
        .then((draft) => {
          existing.saved = draft;
          existing.current =
            existing.generation === generation
              ? { ...draft }
              : {
                  ...existing.current,
                  revision: draft.revision,
                  scheduled_id: draft.scheduled_id,
                  scheduled_revision: draft.scheduled_revision,
                  thread_ts: draft.thread_ts,
                };
          changed();
        })
        .catch((reason: unknown) => {
          existing.error =
            "Cancellation not confirmed. Your text is kept; check Scheduled before trying again.";
          changed();
          throw reason;
        });
      existing.saving = work;
      try {
        await work;
        return await promise;
      } finally {
        existing.saving = undefined;
        changed();
      }
    } finally {
      if (existing) existing.consuming = false;
    }
  }
  return {
    loading,
    loadError: loadError || refreshError,
    retry: () => {
      if (refreshError && !loadError) void refresh().catch(() => {});
      else retry((n) => n + 1);
    },
    get,
    change,
    recover,
    refresh,
    send,
    flush,
    adoptScheduled,
    consume,
    cancelRow,
    list: () =>
      [...entries.current.values()].filter(
        (value) =>
          !value.current.scheduled_id &&
          ((!value.current.deleted &&
            hasRichContent(value.current.text, value.current.blocks)) ||
            Boolean(value.error)),
      ),
  };
}

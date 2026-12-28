import { useEffect, useRef, useState } from "react";
import {
  DraftConflict,
  isInvalidScheduleTime,
  postMessage,
  loadDraft,
  loadDrafts,
  saveDraft,
  scheduleDraft,
  type SavedDraft,
} from "./api";

import { hasRichContent, sameBlocks, type RichBlocks } from "./rich-text";

function sameContent(
  a: { text: string; blocks: RichBlocks | null },
  b: { text: string; blocks: RichBlocks | null },
) {
  return a.text === b.text && sameBlocks(a.blocks, b.blocks);
}
type Entry = {
  saved: SavedDraft;
  text: string;
  blocks: RichBlocks | null;
  known: boolean;
  saving?: Promise<void>;
  consuming?: boolean;
  error: string;
  generation: number;
  sendError?: boolean;
};
const keyOf = (channel: string, thread = "") =>
  JSON.stringify([channel, thread]);

// One queue per target prevents late saves from replacing newer local edits.
export function useDrafts() {
  const entries = useRef(new Map<string, Entry>());
  const alive = useRef(true);
  const [, render] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [refreshError, setRefreshError] = useState("");
  const [attempt, retry] = useState(0);
  function changed() {
    if (alive.current) render((n) => n + 1);
  }
  useEffect(() => {
    alive.current = true;
    const abort = new AbortController();
    setLoading(true);
    setLoadError("");
    loadDrafts(abort.signal)
      .then((drafts) => {
        if (abort.signal.aborted) return;
        for (const saved of drafts)
          entries.current.set(keyOf(saved.channel, saved.thread_ts), {
            saved,
            text: saved.text,
            blocks: saved.blocks,
            known: true,
            error: "",
            generation: 0,
          });
        setLoading(false);
        changed();
      })
      .catch(() => {
        if (!abort.signal.aborted) {
          setLoading(false);
          setLoadError("Could not load saved drafts. Retry before composing.");
        }
      });
    return () => {
      alive.current = false;
      abort.abort();
    };
  }, [attempt]);

  // Adopt out-of-band saves without replacing local, saving or failed entries.
  async function refresh() {
    if (loading || loadError) return;
    const before = new Map(
      [...entries.current].map(([key, value]) => [key, { ...value }]),
    );
    try {
      const drafts = await loadDrafts();
      if (!alive.current) return;
      const listed = new Set<string>();
      for (const saved of drafts) {
        const key = keyOf(saved.channel, saved.thread_ts);
        listed.add(key);
        const current = entries.current.get(key);
        const previous = before.get(key);
        if (current && !unchanged(previous, current)) continue;
        const value = entry(saved.channel, saved.thread_ts);
        if (
          !adoptable(value) ||
          (value.known && saved.revision < value.saved.revision)
        )
          continue;
        value.saved = saved;
        value.text = saved.text;
        value.blocks = saved.blocks;
        value.known = true;
        value.generation++;
      }
      // A clean listed draft that the server no longer lists was cleared
      // elsewhere; the next edit reloads its revision before saving.
      for (const [key, value] of entries.current) {
        if (
          listed.has(key) ||
          !value.known ||
          !hasRichContent(value.saved.text, value.saved.blocks) ||
          !unchanged(before.get(key), value) ||
          !adoptable(value)
        )
          continue;
        value.saved = { ...value.saved, text: "", blocks: null };
        value.text = "";
        value.blocks = null;
        value.known = false;
        value.generation++;
      }
      setRefreshError("");
      changed();
    } catch (reason) {
      if (alive.current)
        setRefreshError(
          "Could not refresh saved drafts. Retry before continuing; your local drafts are kept.",
        );
      throw reason;
    }
  }
  function unchanged(previous: Entry | undefined, current: Entry) {
    return (
      previous !== undefined &&
      previous.saved === current.saved &&
      previous.text === current.text &&
      previous.blocks === current.blocks &&
      previous.generation === current.generation &&
      previous.error === current.error &&
      previous.sendError === current.sendError
    );
  }
  function adoptable(value: Entry) {
    return (
      !value.saving &&
      !value.consuming &&
      !value.error &&
      sameContent(value, value.saved)
    );
  }
  function entry(channel: string, thread = "") {
    const key = keyOf(channel, thread);
    let value = entries.current.get(key);
    if (!value) {
      value = {
        saved: {
          channel,
          thread_ts: thread,
          text: "",
          blocks: null,
          revision: 0,
        },
        text: "",
        blocks: null,
        known: false,
        error: "",
        generation: 0,
      };
      entries.current.set(key, value);
    }
    return value;
  }
  async function flush(channel: string, thread = ""): Promise<SavedDraft> {
    const value = entry(channel, thread);
    if (value.saving) await value.saving;
    if (value.error) throw new Error(value.error);
    if (value.known && sameContent(value, value.saved))
      return { ...value.saved };
    const work = (async () => {
      try {
        if (!value.known) {
          const current = await loadDraft(channel, thread);
          if (!sameContent(current, value.saved))
            throw new DraftConflict(current);
          value.saved = current;
          value.known = true;
        }
        while (!sameContent(value, value.saved)) {
          value.saved = await saveDraft({
            ...value.saved,
            text: value.text,
            blocks: value.blocks,
          });
          changed();
        }
      } catch (reason) {
        value.sendError = false;
        value.error =
          reason instanceof DraftConflict
            ? "A saved draft changed in another session. Your text is kept; check the saved version before replacing it."
            : "Draft save not confirmed. Your text is kept here; check the saved version before leaving or retrying.";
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
    channel: string,
    text: string,
    thread = "",
    blocks: RichBlocks | null = null,
  ) {
    const value = entry(channel, thread);
    value.text = text;
    value.blocks = blocks;
    value.generation++;
    changed();
    if (!loading && !loadError) void flush(channel, thread).catch(() => {});
  }
  // Confirmed single delete: local text is only cleared after the server
  // confirms, so a failed delete keeps the draft and its text recoverable.
  async function discard(channel: string, thread: string, generation: number) {
    const value = entry(channel, thread);
    if (
      value.generation !== generation ||
      value.saving ||
      value.consuming ||
      value.error ||
      !value.known ||
      !sameContent(value, value.saved)
    )
      return false;
    value.consuming = true;
    const work = saveDraft({ ...value.saved, text: "", blocks: null })
      .then((saved) => {
        value.saved = saved;
        if (value.generation === generation) {
          value.text = "";
          value.blocks = null;
          value.generation++;
        }
      })
      .catch((reason: unknown) => {
        value.sendError = false;
        value.error =
          reason instanceof DraftConflict
            ? "A saved draft changed in another session. Your text is kept; check the saved version before deleting."
            : "Draft delete not confirmed. Your text is kept here; check the saved version before retrying.";
      });
    value.saving = work;
    changed();
    try {
      await work;
    } finally {
      value.saving = undefined;
      value.consuming = false;
      changed();
    }
    return !value.error;
  }
  async function recover(channel: string, thread = "", replace = false) {
    const value = entry(channel, thread);
    if (value.saving) return;
    const generation = value.generation;
    try {
      const current = await loadDraft(channel, thread);
      value.saved = current;
      value.known = true;
      if (!replace && value.generation !== generation) {
        value.error =
          "You edited while recovering. Your newer text is kept; choose which draft to use again.";
        changed();
        return;
      }
      if (!replace) {
        value.text = current.text;
        value.blocks = current.blocks;
        value.generation++;
      }
      value.error = "";
      value.sendError = false;
      changed();
      if (replace) await flush(channel, thread);
    } catch {
      value.error = "Could not recover saved draft. Your local text is kept.";
      changed();
    }
  }
  async function send(
    channel: string,
    text: string,
    thread = "",
    blocks: RichBlocks | null = null,
    fileIds: string[] = [],
  ) {
    const value = entry(channel, thread);
    if (value.consuming) throw new Error("Draft action already in progress.");
    value.consuming = true;
    try {
      const submitted = await flush(channel, thread);
      if (submitted.text !== text || !sameBlocks(submitted.blocks, blocks))
        throw new Error("Draft changed before sending.");
      const generation = value.generation;
      const posted = postMessage(
        channel,
        text,
        thread || undefined,
        submitted,
        fileIds,
      );
      const work = posted
        .then(() => {
          value.saved = {
            ...submitted,
            text: "",
            blocks: null,
            revision: submitted.revision + 1,
          };
          if (value.generation === generation) {
            value.text = "";
            value.blocks = null;
          }
          changed();
        })
        .catch((reason: unknown) => {
          value.sendError = true;
          value.error =
            "Send not confirmed. Your text is kept; check history before sending again or replacing the saved draft.";
          changed();
          throw reason;
        });
      // Autosaves wait for the transaction that posts and clears this revision.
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
  async function schedule(
    channel: string,
    text: string,
    thread = "",
    blocks: RichBlocks | null = null,
    when: { date: string; time: string },
  ) {
    const value = entry(channel, thread);
    if (value.consuming) throw new Error("Draft action already in progress.");
    value.consuming = true;
    try {
      const submitted = await flush(channel, thread);
      if (submitted.text !== text || !sameBlocks(submitted.blocks, blocks))
        throw new Error("Draft changed before scheduling.");
      const generation = value.generation;
      const posted = scheduleDraft(submitted, when);
      const work = posted
        .then((result) => {
          value.saved = result.draft;
          if (value.generation === generation) {
            value.text = "";
            value.blocks = null;
          }
          changed();
        })
        .catch((reason: unknown) => {
          if (!isInvalidScheduleTime(reason)) {
            value.sendError = true;
            value.error =
              "Schedule not confirmed. Your text is kept; check Scheduled before trying again or replacing the saved draft.";
            changed();
          }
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
  return {
    loading,
    loadError: loadError || refreshError,
    retry: () => {
      if (refreshError && !loadError) void refresh().catch(() => {});
      else retry((n) => n + 1);
    },
    refresh,
    discard,
    get: entry,
    change,
    flush,
    send,
    schedule,
    recover,
    list: () =>
      [...entries.current.values()].filter(
        (value) =>
          hasRichContent(value.text, value.blocks) || Boolean(value.error),
      ),
  };
}

export function DraftStatus({
  value,
  onRecover,
}: {
  value: Pick<Entry, "error" | "saving" | "sendError">;
  onRecover(replace: boolean): void;
}) {
  return value.error ? (
    <div className="draft-status" role={value.sendError ? undefined : "alert"}>
      {value.error}{" "}
      <button type="button" onClick={() => onRecover(false)}>
        Use saved draft
      </button>{" "}
      <button type="button" onClick={() => onRecover(true)}>
        Replace saved draft with my text
      </button>
    </div>
  ) : value.saving ? (
    <p className="draft-status" role="status">
      Saving draft…
    </p>
  ) : null;
}

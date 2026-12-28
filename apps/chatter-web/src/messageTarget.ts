import { ApiRejection, loadReplies, type Message } from "./api";

/** The server answered, and the message is not there. */
export class MissingMessageTarget extends Error {}
/** The read itself failed, so the message may still exist. */
export class UnconfirmedMessageTargetRead extends Error {}

/** Reads one message through its thread and checks that the link describes it correctly. */
export async function readForwardTarget(
  channel: string,
  ts: string,
  thread: string | null,
  signal?: AbortSignal,
): Promise<Message> {
  let cursor = "";
  let parent: string | undefined;
  let candidate: Message | undefined;
  let liveChild = false;
  const seen = new Set<string>();
  do {
    const page = await loadReplies(channel, ts, cursor, signal).catch(
      (reason) => {
        if (
          reason instanceof ApiRejection &&
          reason.message === "thread_not_found"
        )
          throw new MissingMessageTarget();
        if (!(reason instanceof ApiRejection))
          throw new UnconfirmedMessageTargetRead();
        throw reason;
      },
    );
    if (!parent) {
      const first = page.messages[0];
      if (!first || first.thread_ts !== first.ts)
        throw new Error("unavailable");
      parent = first.ts;
      if (thread === null ? parent !== ts : parent !== thread)
        throw new Error("unavailable");
    }
    for (const row of page.messages) {
      if (row.thread_ts !== parent) throw new Error("unavailable");
      if (row.ts === ts) candidate = row;
      if (row.ts !== parent && !row.deleted) liveChild = true;
    }
    cursor = page.nextCursor;
    if (cursor && seen.has(cursor)) throw new Error("unavailable");
    if (cursor) seen.add(cursor);
  } while (
    cursor &&
    (!candidate || (candidate.deleted && ts === parent && !liveChild))
  );
  if (
    !candidate ||
    (candidate.deleted &&
      !((thread === null || thread === ts) && parent === ts && liveChild))
  )
    throw new MissingMessageTarget();
  if (ts !== parent && thread !== parent) throw new Error("unavailable");
  return candidate;
}

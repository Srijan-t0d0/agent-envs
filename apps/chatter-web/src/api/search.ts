// Slack-shaped search over the caller's conversations.
import { request } from "./client";
import { type HostedFile, chatFile } from "./message-shapes";
import { array, number, object, string } from "./values";
import { type RichBlocks, parseBlocks } from "../rich-text";

export type SearchMatch = {
  channel: string;
  ts: string;
  thread_ts: string | null;
  user: string;
  text: string;
  blocks: RichBlocks | null;
  permalink: string;
};

export type SearchPaging = { page: number; pages: number; total: number };

export type SearchSort = "score" | "newest" | "oldest";

export async function searchMessages(
  query: string,
  page = 1,
  count = 20,
  signal?: AbortSignal,
  sort?: SearchSort,
): Promise<{ matches: SearchMatch[]; paging: SearchPaging }> {
  const params = new URLSearchParams({
    query,
    page: String(page),
    count: String(count),
  });
  // Most relevant / Newest / Oldest.
  if (sort === "score") params.set("sort", "score");
  if (sort === "oldest") params.set("sort_dir", "asc");
  const body = await request(`/api/search.messages?${params}`, { signal });
  const messages = object(body.messages);
  const paging = object(messages.paging);
  return {
    matches: array(messages.matches).map((value) => {
      const row = object(value);
      return {
        channel: string(object(row.channel).id),
        ts: string(row.ts),
        thread_ts: typeof row.thread_ts === "string" ? row.thread_ts : null,
        user: string(row.user),
        text: string(row.text),
        blocks: parseBlocks(row.blocks),
        permalink: string(row.permalink),
      };
    }),
    paging: {
      page: number(paging.page),
      pages: number(paging.pages),
      total: number(paging.total),
    },
  };
}

export async function searchFiles(
  query: string,
  signal?: AbortSignal,
): Promise<HostedFile[]> {
  const params = new URLSearchParams({ query, count: "100" });
  const body = await request(`/api/search.files?${params}`, { signal });
  return array(object(body.files).matches)
    .map(chatFile)
    .filter((file): file is HostedFile => file.mode === "hosted");
}

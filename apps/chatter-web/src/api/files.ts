// Files: uploads, snippets and the file list.
import { jsonPost, request } from "./client";
import { type HostedFile, chatFile } from "./message-shapes";
import { array } from "./values";

export async function uploadFile(
  file: File,
  signal?: AbortSignal,
): Promise<HostedFile> {
  const form = new FormData();
  form.append("file", file, file.name);
  form.append("filename", file.name);
  const body = await request("/api/files.upload", {
    method: "POST",
    body: form,
    signal,
  });
  const uploaded = chatFile(body.file);
  if (uploaded.mode !== "hosted") throw new Error("Upload not confirmed.");
  return uploaded;
}

export async function deleteFile(id: string): Promise<void> {
  await jsonPost("/api/files.delete", { file: id });
}

export async function listFiles(signal?: AbortSignal): Promise<HostedFile[]> {
  const body = await request("/api/files.list?count=1000", { signal });
  return array(body.files)
    .map(chatFile)
    .filter((file): file is HostedFile => file.mode === "hosted");
}

/** Upload a snippet and, optionally, share it with a comment (files.upload channels/initial_comment). */
export async function uploadSnippet(
  file: File,
  title: string,
  share?: { channel: string; comment: string; threadTs?: string },
): Promise<HostedFile> {
  const form = new FormData();
  form.append("file", file, file.name);
  form.append("filename", file.name);
  if (title) form.append("title", title);
  if (share) {
    form.append("channels", share.channel);
    if (share.comment) form.append("initial_comment", share.comment);
    if (share.threadTs) form.append("thread_ts", share.threadTs);
  }
  const body = await request("/api/files.upload", {
    method: "POST",
    body: form,
  });
  const uploaded = chatFile(body.file);
  if (uploaded.mode !== "hosted") throw new Error("Upload not confirmed.");
  return uploaded;
}

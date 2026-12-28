import type { TrialFile } from "@/client/types.gen.ts";

/** Where to load a run's file from. It differs between a Harbor trial and an attempt. */
export type BuildFileUrl = (file: TrialFile) => string;

export function trialFileUrl(
  jobId: string,
  trialName: string,
  file: TrialFile,
): string {
  const trialUrl = `/api/jobs/${encodeURIComponent(jobId)}/trials/${encodeURIComponent(trialName)}`;
  return `${trialUrl}/files/${file.folder}/${encodePath(file.path)}`;
}

export function attemptFileUrl(attemptId: string, file: TrialFile): string {
  return `/api/engine/attempts/${attemptId}/files/${encodePath(file.path)}`;
}

function encodePath(path: string): string {
  return path.split("/").map(encodeURIComponent).join("/");
}

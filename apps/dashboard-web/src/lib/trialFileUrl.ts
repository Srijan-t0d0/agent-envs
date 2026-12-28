import type { TrialFile } from "@/client/types.gen.ts";

export function trialFileUrl(
  jobId: string,
  trialName: string,
  file: TrialFile,
): string {
  const trialUrl = `/api/jobs/${encodeURIComponent(jobId)}/trials/${encodeURIComponent(trialName)}`;
  const encodedPath = file.path.split("/").map(encodeURIComponent).join("/");
  return `${trialUrl}/files/${file.folder}/${encodedPath}`;
}

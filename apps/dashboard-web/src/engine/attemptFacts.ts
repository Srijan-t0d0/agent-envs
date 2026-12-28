import type { AttemptSummary } from "@/client/types.gen.ts";

/** What acted in this attempt, in a few words: its script or its model. */
export function describeActor(attempt: AttemptSummary): string | null {
  return attempt.script ? `script: ${attempt.script}` : attempt.model;
}

/** How long it took, or has taken so far; null before it starts. */
export function measureDuration(attempt: AttemptSummary): number | null {
  if (attempt.duration_seconds !== null) return attempt.duration_seconds;
  if (attempt.status !== "running" || !attempt.started_at) return null;
  return Math.round((Date.now() - Date.parse(attempt.started_at)) / 1000);
}

import type { AttemptStatus, AttemptSummary } from "@/client/types.gen.ts";

export type ProgressGroup =
  | "passed"
  | "failed"
  | "broken"
  | "cancelled"
  | "running"
  | "waiting";

export type JobProgress = Record<ProgressGroup, number> & {
  total: number;
  finished: number;
  retries: number;
};

const GROUPS: Partial<Record<AttemptStatus, ProgressGroup>> = {
  succeeded: "passed",
  task_failed: "failed",
  cancelled: "cancelled",
  running: "running",
  queued: "waiting",
};

export function countProgress(attempts: AttemptSummary[]): JobProgress {
  const progress: JobProgress = {
    passed: 0,
    failed: 0,
    broken: 0,
    cancelled: 0,
    running: 0,
    waiting: 0,
    total: attempts.length,
    finished: 0,
    retries: attempts.filter(({ retry_of }) => retry_of !== null).length,
  };
  // Every other status means that nobody knows what the agent would have done.
  for (const { status } of attempts) progress[GROUPS[status] ?? "broken"] += 1;
  progress.finished = progress.total - progress.running - progress.waiting;
  return progress;
}

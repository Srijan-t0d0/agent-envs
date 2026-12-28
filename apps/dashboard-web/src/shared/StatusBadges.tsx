import { Badge } from "@/components/ui/badge";
import type {
  CheckCounts,
  JobState,
  Stage,
  StatusCounts,
  TrialStatus,
} from "@/client/types.gen.ts";

const TRIAL_STATUSES: Record<TrialStatus, { label: string; color: string }> = {
  passed: { label: "Passed", color: "bg-good/12 text-good" },
  failed: { label: "Failed", color: "bg-bad/12 text-bad" },
  no_result: { label: "No result", color: "bg-warn/14 text-warn" },
  running: { label: "Running", color: "bg-focus/12 text-focus" },
  cancelled: { label: "Cancelled", color: "bg-muted text-muted-foreground" },
};

const JOB_STATES: Record<JobState, { label: string; color: string }> = {
  running: { label: "Running", color: "bg-focus/12 text-focus" },
  stopped: { label: "Stopped early", color: "bg-warn/14 text-warn" },
  finished: { label: "Finished", color: "bg-muted text-muted-foreground" },
};

export const STAGES: Record<Stage, string> = {
  starting: "Starting",
  agent: "Agent working",
  grading: "Grading",
};

type TrialStatusBadgeProps = { status: TrialStatus; stage?: Stage | null };

/** A running rollout says what it is busy with, if that was recorded. */
export function TrialStatusBadge({ status, stage }: TrialStatusBadgeProps) {
  const { label, color } = TRIAL_STATUSES[status];
  return <Badge className={color}>{stage ? STAGES[stage] : label}</Badge>;
}

export function JobStateBadge({ state }: { state: JobState }) {
  const { label, color } = JOB_STATES[state];
  return <Badge className={color}>{label}</Badge>;
}

/** Whether the scripts that test a task ended as they should. */
export function CheckCount({ checks }: { checks: CheckCounts }) {
  if (checks.checks === 0)
    return <span className="text-muted-foreground">none</span>;
  const areAllExpected = checks.as_expected === checks.checks;
  return (
    <span
      className={
        areAllExpected ? "text-muted-foreground" : "font-semibold text-bad"
      }
    >
      {checks.as_expected} of {checks.checks} as expected
    </span>
  );
}

/** Passes out of graded rollouts, always naming the ones that were left out. */
export function PassCount({ counts }: { counts: StatusCounts }) {
  const ungradedParts = [
    { count: counts.no_result, label: "no result" },
    { count: counts.running, label: "running" },
    { count: counts.cancelled, label: "cancelled" },
  ]
    .filter(({ count }) => count > 0)
    .map(({ count, label }) => `${count} ${label}`);
  return (
    <span className="tabular-nums">
      <span className={counts.failed > 0 ? "font-semibold" : ""}>
        {counts.graded > 0
          ? `${counts.passed} of ${counts.graded}`
          : counts.trials > 0
            ? "none graded"
            : "not run yet"}
      </span>
      {ungradedParts.length > 0 && (
        <span className="text-muted-foreground">
          {" "}
          + {ungradedParts.join(", ")}
        </span>
      )}
    </span>
  );
}

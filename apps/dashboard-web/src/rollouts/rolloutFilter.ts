import type { TrialStatus, Rollout } from "@/client/types.gen.ts";
import type { RolloutFilter } from "@/lib/route.ts";

export const FILTER_LABELS: Record<RolloutFilter, string> = {
  all: "All",
  failed: "Failed",
  no_result: "No result",
  passed: "Passed",
};

const STATUS_ORDER: TrialStatus[] = [
  "failed",
  "no_result",
  "running",
  "cancelled",
  "passed",
];

/** The rollouts a filter keeps, the ones to look into first. */
export function selectRollouts(
  rollouts: Rollout[],
  filter: RolloutFilter,
): Rollout[] {
  return rollouts
    .filter((rollout) => filter === "all" || rollout.status === filter)
    .sort(
      (first, second) =>
        STATUS_ORDER.indexOf(first.status) -
        STATUS_ORDER.indexOf(second.status),
    );
}

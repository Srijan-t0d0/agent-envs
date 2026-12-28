import { ChevronLeft, ChevronRight } from "lucide-react";

import { getTask } from "@/client/sdk.gen.ts";
import type { Rollout } from "@/client/types.gen.ts";
import { Button } from "@/components/ui/button";
import { type RolloutFilter, rolloutHref } from "@/lib/route.ts";
import { useRequest } from "@/lib/useRequest.ts";
import { FILTER_LABELS, selectRollouts } from "@/rollouts/rolloutFilter.ts";

type RolloutSwitcherProps = {
  task: { environment: string; name: string };
  jobId: string;
  trialName: string;
  filter: RolloutFilter;
};

/** Goes to the rollout before or after this one, in the order of the task's page. */
export function RolloutSwitcher({
  task,
  jobId,
  trialName,
  filter,
}: RolloutSwitcherProps) {
  const { body: taskDetail } = useRequest(
    `${task.environment}/${task.name}`,
    () =>
      getTask({
        path: { environment: task.environment, task_name: task.name },
      }),
  );
  if (!taskDetail) return null;
  const isThisOne = (rollout: Rollout) =>
    rollout.job_id === jobId && rollout.name === trialName;
  const isCheck = taskDetail.check_rollouts.some(isThisOne);
  const rollouts = isCheck
    ? taskDetail.check_rollouts
    : selectRollouts(taskDetail.rollouts, filter);
  const position = rollouts.findIndex(isThisOne);
  if (position === -1 || rollouts.length < 2) return null;
  const openRollout = ({ job_id, name }: Rollout) => {
    window.location.hash = rolloutHref(job_id, name, { filter });
  };
  const listName = isCheck
    ? "Check"
    : filter === "all"
      ? "Rollout"
      : FILTER_LABELS[filter];
  return (
    <div className="flex items-center gap-1 text-xs text-muted-foreground">
      <Button
        size="icon-sm"
        variant="ghost"
        aria-label="Previous rollout"
        disabled={position === 0}
        onClick={() => openRollout(rollouts[position - 1])}
      >
        <ChevronLeft />
      </Button>
      {listName} {position + 1} of {rollouts.length}
      <Button
        size="icon-sm"
        variant="ghost"
        aria-label="Next rollout"
        disabled={position === rollouts.length - 1}
        onClick={() => openRollout(rollouts[position + 1])}
      >
        <ChevronRight />
      </Button>
    </div>
  );
}

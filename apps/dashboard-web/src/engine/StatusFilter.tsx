import type { AttemptStatus, AttemptSummary } from "@/client/types.gen.ts";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";

import { ATTEMPT_STATUSES } from "./attemptStatus.ts";

export type ChosenStatus = AttemptStatus | "all";

type StatusFilterProps = {
  attempts: AttemptSummary[];
  chosenStatus: ChosenStatus;
  onChooseStatus: (status: ChosenStatus) => void;
};

/** How many attempts have each status. Choosing one shows only those. */
export function StatusFilter({
  attempts,
  chosenStatus,
  onChooseStatus,
}: StatusFilterProps) {
  const statuses = Object.keys(ATTEMPT_STATUSES) as AttemptStatus[];
  const countStatus = (status: AttemptStatus) =>
    attempts.filter((attempt) => attempt.status === status).length;
  return (
    <ToggleGroup
      type="single"
      size="sm"
      variant="outline"
      spacing={1}
      className="flex-wrap"
      aria-label="Show attempts"
      value={chosenStatus}
      onValueChange={(value) =>
        onChooseStatus((value || "all") as ChosenStatus)
      }
    >
      <ToggleGroupItem value="all">All {attempts.length}</ToggleGroupItem>
      {statuses
        .filter((status) => countStatus(status) > 0 || status === chosenStatus)
        .map((status) => (
          <ToggleGroupItem key={status} value={status}>
            {ATTEMPT_STATUSES[status].label} {countStatus(status)}
          </ToggleGroupItem>
        ))}
    </ToggleGroup>
  );
}

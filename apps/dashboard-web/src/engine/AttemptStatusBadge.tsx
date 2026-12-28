import type { AttemptSummary } from "@/client/types.gen.ts";
import { Badge } from "@/components/ui/badge";
import { STAGES } from "@/shared/StatusBadges.tsx";

import { ATTEMPT_STATUSES } from "./attemptStatus.ts";

/** A running attempt says what it is busy with, if that was recorded. */
export function AttemptStatusBadge({ attempt }: { attempt: AttemptSummary }) {
  const { status, stage, is_cancel_requested } = attempt;
  const { label, color, Icon } = ATTEMPT_STATUSES[status];
  const isStopping = status === "running" && is_cancel_requested;
  return (
    <Badge className={color}>
      {Icon && <Icon />}
      {isStopping ? "Cancelling" : stage ? STAGES[stage] : label}
    </Badge>
  );
}

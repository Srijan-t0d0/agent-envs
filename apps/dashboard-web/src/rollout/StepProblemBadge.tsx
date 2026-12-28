import type { Step } from "@/client/types.gen.ts";
import { Badge } from "@/components/ui/badge";

import { findStepProblem } from "./stepProblem.ts";

export function StepProblemBadge({ step }: { step: Step }) {
  const problem = findStepProblem(step);
  if (!problem) return null;
  return (
    <Badge
      className={
        problem.tone === "bad" ? "bg-bad/12 text-bad" : "bg-warn/14 text-warn"
      }
    >
      {problem.label}
    </Badge>
  );
}

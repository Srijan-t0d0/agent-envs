import type { Step } from "@/client/types.gen.ts";
import { cn } from "@/lib/utils";

import { findStepProblem } from "./stepProblem.ts";

type RunOverviewProps = {
  steps: Step[];
  selectedStep: number;
  onSelectStep: (stepNumber: number) => void;
};

/**
 * One segment per step, always the full run, to show whether problems come early,
 * late or in a row. The filmstrip offers the same steps to keyboards and readers.
 */
export function RunOverview({
  steps,
  selectedStep,
  onSelectStep,
}: RunOverviewProps) {
  return (
    <div aria-hidden className="flex h-3 gap-px">
      {steps.map((step) => {
        const problem = findStepProblem(step);
        return (
          <div
            key={step.number}
            title={`Step ${step.number}${problem ? `: ${problem.label}` : ""}`}
            onClick={() => onSelectStep(step.number)}
            className={cn(
              "flex-1 cursor-pointer rounded-xs bg-muted-foreground/25 hover:bg-muted-foreground/50",
              problem?.tone === "warn" && "bg-warn/70 hover:bg-warn",
              problem?.tone === "bad" && "bg-bad/80 hover:bg-bad",
              step.number === selectedStep && "ring-2 ring-focus",
            )}
          />
        );
      })}
    </div>
  );
}

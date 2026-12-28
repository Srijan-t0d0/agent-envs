import type { MouseEvent } from "react";

import type { Step } from "@/client/types.gen.ts";
import { describeStep } from "@/entities/describeAction.ts";
import { cn } from "@/lib/utils";

import { StepEntities } from "./StepEntities.tsx";

type TranscriptStepProps = {
  step: Step;
  isSelected: boolean;
  isTabStop: boolean; // one row is, so Tab does not walk through every step
  areToolCallsOpen: boolean;
  onSelect: () => void;
};

/**
 * One turn. Clicking anywhere on it selects it, except on something that opens, or
 * while copying text. The number is the button that keyboards and readers use.
 */
export function TranscriptStep({
  step,
  isSelected,
  isTabStop,
  areToolCallsOpen,
  onSelect,
}: TranscriptStepProps) {
  const handleClick = (event: MouseEvent<HTMLLIElement>) => {
    const isOnButton = (event.target as Element).closest("button") !== null;
    const isCopyingText = window.getSelection()?.type === "Range";
    if (!isOnButton && !isCopyingText) onSelect();
  };
  return (
    <li
      aria-current={isSelected ? "step" : undefined}
      onClick={handleClick}
      className={cn(
        "grid cursor-pointer has-[[data-step-button]:focus-visible]:ring-2 has-[[data-step-button]:focus-visible]:ring-focus has-[[data-step-button]:focus-visible]:ring-inset grid-cols-[1.5rem_1fr] gap-2 border-b border-l-2 border-l-transparent px-3 py-3 hover:bg-muted/40",
        isSelected && "border-l-focus bg-focus/8 hover:bg-focus/8",
      )}
    >
      <button
        type="button"
        data-step-button
        tabIndex={isTabStop ? 0 : -1}
        aria-label={`Step ${step.number}: ${describeStep(step)}`}
        onClick={onSelect}
        className="self-start text-right text-xs leading-5 text-muted-foreground tabular-nums outline-none"
      >
        {step.number}
      </button>
      <div className="min-w-0">
        <StepEntities step={step} areToolCallsOpen={areToolCallsOpen} />
      </div>
    </li>
  );
}

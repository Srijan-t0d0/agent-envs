import { useState } from "react";

import type { Step } from "@/client/types.gen.ts";
import { trialFileUrl } from "@/lib/trialFileUrl.ts";
import { cn } from "@/lib/utils";

import { describeStep } from "@/entities/describeAction.ts";
import { findStepProblem } from "./stepProblem.ts";

type TimelineFrameProps = {
  jobId: string;
  trialName: string;
  step: Step;
  isSelected: boolean;
  onSelect: () => void;
};

/** One step's screen, with a dot where the agent acted and a bar if it went wrong. */
export function TimelineFrame({
  jobId,
  trialName,
  step,
  isSelected,
  onSelect,
}: TimelineFrameProps) {
  const [imageSize, setImageSize] = useState<{
    width: number;
    height: number;
  }>();
  const problem = findStepProblem(step);
  const screenshot = step.screenshot_before ?? step.screenshot_after;
  const description = [
    `Step ${step.number}: ${describeStep(step)}`,
    problem?.label,
  ]
    .filter(Boolean)
    .join(". ");
  const { x, y } = step.action ?? {};
  return (
    <button
      type="button"
      data-step-button
      tabIndex={isSelected ? 0 : -1}
      title={description}
      aria-label={description}
      aria-current={isSelected ? "step" : undefined}
      onClick={onSelect}
      className={cn(
        "relative shrink-0 overflow-hidden rounded-md border bg-muted outline-none hover:border-foreground/50 focus-visible:ring-2 focus-visible:ring-focus",
        screenshot ? "h-14 w-25" : "h-8 w-9",
        isSelected && "border-focus ring-2 ring-focus",
      )}
    >
      {screenshot && (
        <img
          src={trialFileUrl(jobId, trialName, screenshot)}
          alt=""
          loading="lazy"
          className="size-full object-fill"
          onLoad={({ currentTarget }) =>
            setImageSize({
              width: currentTarget.naturalWidth,
              height: currentTarget.naturalHeight,
            })
          }
        />
      )}
      {imageSize && x != null && y != null && (
        <span
          className="absolute size-2 -translate-1/2 rounded-full bg-red-500 ring-2 ring-white"
          style={{
            left: `${(100 * x) / imageSize.width}%`,
            top: `${(100 * y) / imageSize.height}%`,
          }}
        />
      )}
      <span
        className={cn(
          "absolute top-0 left-0 px-1 text-[11px] leading-4 tabular-nums",
          screenshot && "rounded-br-sm bg-background/85",
        )}
      >
        {step.number}
      </span>
      {problem && (
        <span
          className={cn(
            "absolute inset-x-0 bottom-0 h-1.5",
            problem.tone === "bad" ? "bg-bad" : "bg-warn",
          )}
        />
      )}
    </button>
  );
}

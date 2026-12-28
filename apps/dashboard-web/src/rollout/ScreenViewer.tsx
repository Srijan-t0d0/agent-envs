import { useState } from "react";

import type { Step } from "@/client/types.gen.ts";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { trialFileUrl } from "@/lib/trialFileUrl.ts";
import { EmptyState } from "@/shared/Notices.tsx";

import { describeStep } from "@/entities/describeAction.ts";
import { ActionMark, KeyboardMark } from "./ActionMark.tsx";
import { findLastPointer } from "./lastPointer.ts";
import { ChangedRegionMark, ScreenOverlay } from "./ScreenOverlay.tsx";

type Moment = "before" | "after";

type ScreenViewerProps = {
  jobId: string;
  trialName: string;
  steps: Step[];
  step: Step;
};

/** What the agent saw and where it acted, or what the screen looked like after. */
export function ScreenViewer({
  jobId,
  trialName,
  steps,
  step,
}: ScreenViewerProps) {
  const [chosenMoment, setChosenMoment] = useState<Moment>("before");
  const screenshots = {
    before: step.screenshot_before,
    after: step.screenshot_after,
  };
  const otherMoment = chosenMoment === "before" ? "after" : "before";
  const moment = screenshots[chosenMoment] ? chosenMoment : otherMoment;
  const screenshot = screenshots[moment];
  const lastPointer = findLastPointer(steps, step);
  return (
    <div className="flex h-full min-h-0 flex-col gap-2">
      <div className="flex flex-wrap items-center gap-3">
        <ToggleGroup
          type="single"
          size="sm"
          variant="outline"
          spacing={0}
          aria-label="Moment"
          value={moment}
          onValueChange={(value) => value && setChosenMoment(value as Moment)}
        >
          <ToggleGroupItem value="before" disabled={!screenshots.before}>
            Before
          </ToggleGroupItem>
          <ToggleGroupItem value="after" disabled={!screenshots.after}>
            After
          </ToggleGroupItem>
        </ToggleGroup>
        <p className="min-w-0 flex-1 truncate text-sm">
          <span className="font-medium">{describeStep(step)}</span>{" "}
          <span className="text-muted-foreground">{describeEffect(step)}</span>
        </p>
      </div>
      {step.outcome === "rejected" && step.problem && (
        <p className="font-mono text-xs break-words text-bad">{step.problem}</p>
      )}
      {screenshot ? (
        <figure className="relative min-h-0 flex-1">
          <ScreenOverlay
            imageUrl={trialFileUrl(jobId, trialName, screenshot)}
            description={`Screen ${moment} step ${step.number}. ${describeStep(step)} ${describeEffect(step)}`}
          >
            {moment === "after" && step.screen_change?.region && (
              <ChangedRegionMark region={step.screen_change.region} />
            )}
            {step.action && (
              <g opacity={moment === "after" ? 0.45 : 1}>
                <ActionMark
                  action={step.action}
                  isRefused={step.outcome === "rejected"}
                />
              </g>
            )}
            {moment === "before" && lastPointer && (
              <KeyboardMark
                lastPointer={lastPointer}
                description={describeStep(step)}
              />
            )}
          </ScreenOverlay>
        </figure>
      ) : (
        <EmptyState>This step has no screenshot.</EmptyState>
      )}
    </div>
  );
}

function describeEffect(step: Step): string {
  if (step.outcome === "rejected") return "was refused, so nothing was sent";
  if (!step.screen_change) return "";
  if (step.screen_change.region === null)
    return "made no clear change on screen";
  const percent = step.screen_change.changed_share * 100;
  return `changed ${percent < 1 ? "under 1" : Math.round(percent)}% of the screen`;
}

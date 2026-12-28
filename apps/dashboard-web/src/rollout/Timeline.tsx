import { Pause, Play, SkipForward, StepBack, StepForward } from "lucide-react";
import { useEffect, useRef } from "react";

import type { Step } from "@/client/types.gen.ts";
import { Button } from "@/components/ui/button";
import type { BuildFileUrl } from "@/lib/fileUrl.ts";
import { scrollWithin } from "@/lib/scrollWithin.ts";

import { describeStep } from "@/entities/describeAction.ts";
import { RunOverview } from "./RunOverview.tsx";
import { findStepProblem } from "./stepProblem.ts";
import { TimelineFrame } from "./TimelineFrame.tsx";
import type { StepNavigation } from "./useStepNavigation.ts";

type TimelineProps = {
  buildFileUrl: BuildFileUrl;
  steps: Step[];
  selectedStep: number;
  navigation: StepNavigation;
};

/** Controls, the whole run in one bar, and a filmstrip around the selected step. */
export function Timeline({
  buildFileUrl,
  steps,
  selectedStep,
  navigation,
}: TimelineProps) {
  const stripRef = useRef<HTMLDivElement>(null);
  const hasProblems = steps.some(findStepProblem);

  useEffect(() => {
    scrollWithin(stripRef.current, "[aria-current=step]");
  }, [selectedStep]);

  return (
    <section
      aria-label="Timeline"
      className="shrink-0 space-y-2 border-t px-3 py-2"
    >
      <div className="flex flex-wrap items-center gap-1">
        <Button
          size="icon-sm"
          variant="outline"
          aria-label="Previous step"
          aria-disabled={selectedStep === 1}
          className="aria-disabled:opacity-50"
          onClick={() => navigation.moveBySteps(-1)}
        >
          <StepBack />
        </Button>
        <Button
          size="icon-sm"
          variant="outline"
          aria-label={navigation.isPlaying ? "Pause" : "Play"}
          onClick={navigation.togglePlaying}
        >
          {navigation.isPlaying ? <Pause /> : <Play />}
        </Button>
        <Button
          size="icon-sm"
          variant="outline"
          aria-label="Next step"
          aria-disabled={selectedStep === steps.length}
          className="aria-disabled:opacity-50"
          onClick={() => navigation.moveBySteps(1)}
        >
          <StepForward />
        </Button>
        <Button
          size="sm"
          variant="outline"
          disabled={!hasProblems}
          onClick={navigation.goToNextProblem}
        >
          <SkipForward /> Next problem
        </Button>
        <span className="ml-2 text-sm tabular-nums">
          Step {selectedStep} of {steps.length}
        </span>
        <span className="ml-auto hidden text-xs text-muted-foreground xl:inline">
          ← → step · space play · N next problem
        </span>
      </div>
      <RunOverview
        steps={steps}
        selectedStep={selectedStep}
        onSelectStep={navigation.selectStep}
      />
      <div ref={stripRef} className="relative flex gap-1 overflow-x-auto p-1">
        {steps.map((step) => (
          <TimelineFrame
            key={step.number}
            buildFileUrl={buildFileUrl}
            step={step}
            isSelected={step.number === selectedStep}
            onSelect={() => navigation.selectStep(step.number)}
          />
        ))}
      </div>
      <p
        className="sr-only"
        aria-live={navigation.isPlaying ? "off" : "polite"}
      >
        {announceStep(steps[selectedStep - 1])}
      </p>
    </section>
  );
}

function announceStep(step: Step): string {
  const problem = findStepProblem(step);
  return `Step ${step.number}: ${describeStep(step)}${problem ? `. ${problem.label}` : ""}`;
}

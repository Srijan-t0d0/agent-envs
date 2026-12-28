import { useEffect, useRef, useState } from "react";

import type { Step, TrialDetail } from "@/client/types.gen.ts";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { scrollWithin } from "@/lib/scrollWithin.ts";
import { SectionLabel } from "@/shared/Labels.tsx";
import { EmptyState } from "@/shared/Notices.tsx";
import { TrialStatusBadge } from "@/shared/StatusBadges.tsx";

import { describeStep } from "@/entities/describeAction.ts";
import { findStepProblem } from "./stepProblem.ts";
import { TranscriptStep } from "./TranscriptStep.tsx";

type TranscriptProps = {
  trial: TrialDetail;
  steps: Step[];
  selectedStep: number;
  onSelectStep: (stepNumber: number) => void;
};

/** The run as a conversation: the task above, then every step and how it ended. */
export function Transcript({
  trial,
  steps,
  selectedStep,
  onSelectStep,
}: TranscriptProps) {
  const [shownSteps, setShownSteps] = useState<"all" | "problems">("all");
  const [searchText, setSearchText] = useState("");
  const listRef = useRef<HTMLOListElement>(null);
  const problemCount = steps.filter(findStepProblem).length;
  const visibleSteps = steps.filter(
    (step) =>
      (shownSteps === "all" || findStepProblem(step)) &&
      stepContains(step, searchText),
  );
  const isSelectionShown = visibleSteps.some(
    ({ number }) => number === selectedStep,
  );
  const tabStop = isSelectionShown ? selectedStep : visibleSteps[0]?.number;
  const showAllSteps = () => {
    setShownSteps("all");
    setSearchText("");
  };
  const isWholeRunShown = visibleSteps.length === steps.length;

  useEffect(() => {
    scrollWithin(listRef.current, "[aria-current=step]");
  }, [selectedStep, shownSteps, searchText]);

  return (
    <section aria-label="Transcript" className="flex h-full min-h-0 flex-col">
      <div className="flex items-center gap-2 border-b p-2">
        <ToggleGroup
          type="single"
          size="sm"
          variant="outline"
          spacing={0}
          aria-label="Show steps"
          value={shownSteps}
          onValueChange={(value) =>
            value && setShownSteps(value as "all" | "problems")
          }
        >
          <ToggleGroupItem value="all">All {steps.length}</ToggleGroupItem>
          <ToggleGroupItem value="problems">
            Problems {problemCount}
          </ToggleGroupItem>
        </ToggleGroup>
        <Input
          className="h-7"
          type="search"
          placeholder="Search the transcript"
          aria-label="Search the transcript"
          value={searchText}
          onChange={(event) => setSearchText(event.target.value)}
        />
      </div>
      {trial.instruction && <TaskText instruction={trial.instruction} />}
      {steps.length > 0 && !isSelectionShown && (
        <p className="flex items-center gap-2 border-b px-4 py-2 text-xs text-muted-foreground">
          Step {selectedStep} is hidden by this filter.
          <Button size="xs" variant="outline" onClick={showAllSteps}>
            Show all
          </Button>
        </p>
      )}
      <ol ref={listRef} className="relative min-h-0 flex-1 overflow-y-auto">
        {visibleSteps.map((step) => (
          <TranscriptStep
            key={`${step.number} ${searchText !== ""}`}
            step={step}
            isSelected={step.number === selectedStep}
            isTabStop={step.number === tabStop}
            areToolCallsOpen={searchText !== ""}
            onSelect={() => onSelectStep(step.number)}
          />
        ))}
        {visibleSteps.length === 0 && (
          <li>
            <EmptyState>
              {steps.length > 0
                ? "No step matches."
                : trial.status === "running"
                  ? "Waiting for the first step."
                  : "This run saved no steps."}
            </EmptyState>
          </li>
        )}
        {isWholeRunShown && steps.length > 0 && <RunEnd trial={trial} />}
      </ol>
    </section>
  );
}

/** Stays above the list, because every step is read against it. */
function TaskText({ instruction }: { instruction: string }) {
  const [isExpanded, setIsExpanded] = useState(false);
  return (
    <div className="border-b bg-muted/50 px-4 py-2 text-sm">
      <div className="flex items-center justify-between">
        <SectionLabel>Task</SectionLabel>
        <Button
          size="xs"
          variant="ghost"
          aria-expanded={isExpanded}
          onClick={() => setIsExpanded(!isExpanded)}
        >
          {isExpanded ? "Show less" : "Show all"}
        </Button>
      </div>
      <p
        className={
          isExpanded
            ? "max-h-60 overflow-y-auto whitespace-pre-wrap"
            : "line-clamp-2"
        }
      >
        {instruction}
      </p>
    </div>
  );
}

function RunEnd({ trial }: { trial: TrialDetail }) {
  return (
    <li className="flex flex-wrap items-center gap-2 bg-muted/50 px-4 py-3 text-sm">
      <TrialStatusBadge status={trial.status} stage={trial.stage} />
      {trial.stop_reason && (
        <span>Stopped: {trial.stop_reason.replaceAll("_", " ")}</span>
      )}
      {trial.exception && <span>{trial.exception.type}</span>}
    </li>
  );
}

function stepContains(step: Step, searchText: string): boolean {
  if (!searchText) return true;
  const texts = [
    describeStep(step),
    step.message,
    step.reasoning,
    step.problem,
    JSON.stringify(step.tool_calls),
  ];
  return texts.join("\n").toLowerCase().includes(searchText.toLowerCase());
}

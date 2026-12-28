import type { Step } from "@/client/types.gen.ts";
import { formatCost, formatCount, formatDuration } from "@/lib/format.ts";
import { Muted } from "@/shared/Labels.tsx";

import { StepEntities } from "./StepEntities.tsx";

/** Everything the run recorded about one step. */
export function StepDetail({ step }: { step: Step }) {
  const facts = [
    step.duration_seconds !== null &&
      `took ${formatDuration(step.duration_seconds)}`,
    step.provider_seconds !== null &&
      `model replied in ${formatDuration(step.provider_seconds)}`,
    step.tool_calls.length > 0 &&
      step.tool_seconds !== null &&
      `tools ran for ${formatDuration(step.tool_seconds)}`,
    step.tokens &&
      `${formatCount(step.tokens.input)} tokens in (${formatCount(step.tokens.cached)} cached), ${formatCount(step.tokens.output)} out`,
    step.provider && `served by ${step.provider}`,
    step.cost_usd !== null && `cost ${formatCost(step.cost_usd)}`,
  ].filter(Boolean);
  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-center gap-2">
        <h2 className="text-base font-semibold">Step {step.number}</h2>
        <Muted>{facts.join(" · ")}</Muted>
      </header>
      <StepEntities key={step.number} step={step} areToolCallsOpen />
    </div>
  );
}

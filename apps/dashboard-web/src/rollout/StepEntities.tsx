import type { Step } from "@/client/types.gen.ts";
import { AgentMessage } from "@/entities/AgentMessage.tsx";
import { ErrorBlock } from "@/entities/ErrorBlock.tsx";
import { Reasoning } from "@/entities/Reasoning.tsx";
import { ScreenActionChip } from "@/entities/ScreenActionChip.tsx";
import { ToolCallBlock } from "@/entities/ToolCallBlock.tsx";

import { StepProblemBadge } from "./StepProblemBadge.tsx";

type StepEntitiesProps = {
  step: Step;
  /** The transcript folds tool calls; the step's own tab opens them. */
  areToolCallsOpen: boolean;
};

/**
 * One turn in the order it happened: thought, words, action, and what went wrong.
 * A screen action says it all in one chip, so the transcript leaves out its tool call.
 */
export function StepEntities({ step, areToolCallsOpen }: StepEntitiesProps) {
  const isToolCallNews = areToolCallsOpen || !step.action;
  return (
    <div className="space-y-2">
      {step.reasoning && <Reasoning text={step.reasoning} />}
      {step.message && <AgentMessage text={step.message} />}
      {step.action && (
        <div className="flex flex-wrap items-center gap-2">
          <ScreenActionChip action={step.action} />
          {step.had_no_effect && <StepProblemBadge step={step} />}
        </div>
      )}
      {isToolCallNews &&
        step.tool_calls.map((toolCall, callIndex) => (
          <ToolCallBlock
            key={callIndex}
            toolCall={toolCall}
            isOpenAtFirst={areToolCallsOpen && !step.action}
          />
        ))}
      {step.problem && (
        <ErrorBlock
          title={
            step.outcome === "rejected" ? "Refused by the harness" : "Error"
          }
          text={step.problem}
        />
      )}
      {step.terminal_error && (
        <ErrorBlock title="The run ended here" text={step.terminal_error} />
      )}
    </div>
  );
}

import type { Step } from "@/client/types.gen.ts";

export type StepProblem = {
  label: string;
  tone: "warn" | "bad";
};

/** The one thing worth flagging about a step, or null when nothing stands out. */
export function findStepProblem(step: Step): StepProblem | null {
  if (step.terminal_error) return { label: "Run ended here", tone: "bad" };
  if (step.outcome === "rejected") return { label: "Refused", tone: "bad" };
  if (step.outcome === "failed") return { label: "Error", tone: "bad" };
  if (step.had_no_effect) return { label: "No visible effect", tone: "warn" };
  return null;
}

import {
  Box,
  CirclePause,
  Cloud,
  type LucideIcon,
  TriangleAlert,
} from "lucide-react";

import type { AttemptStatus } from "@/client/types.gen.ts";

type StatusDescription = {
  label: string;
  color: string;
  Icon?: LucideIcon;
  /** What the status does and does not say; left out when the label says it all. */
  meaning?: string;
};

const BROKEN_WORLD = {
  color: "bg-suspect-environment/10 text-suspect-environment",
  Icon: Box,
};

/** In the order a reader needs them: what is happening, verdicts, then the rest. */
export const ATTEMPT_STATUSES: Record<AttemptStatus, StatusDescription> = {
  running: { label: "Running", color: "bg-focus/12 text-focus" },
  queued: { label: "Queued", color: "bg-muted text-muted-foreground" },
  succeeded: { label: "Passed", color: "bg-good/12 text-good" },
  task_failed: {
    label: "Failed",
    color: "bg-bad/12 text-bad",
    meaning: "The agent finished, and the grader found the task not done.",
  },
  agent_error: {
    label: "Agent stopped early",
    color: "bg-warn/14 text-warn",
    meaning:
      "The agent's program ended before the agent was done, so this does not count as a failed task.",
  },
  execution_error: {
    label: "Run broke",
    color: "bg-warn/14 text-warn",
    meaning:
      "The agent's program crashed or ran out of time, so there is no grade. The cause can be the agent or something around it.",
  },
  model_error: {
    label: "Model call failed",
    color: "bg-suspect-provider/10 text-suspect-provider",
    Icon: Cloud,
    meaning:
      "The model's server was down or refused the call. This says nothing about the agent, and the world was fine.",
  },
  setup_error: {
    ...BROKEN_WORLD,
    label: "World did not start",
    meaning: "The agent never ran, so this says nothing about it.",
  },
  verification_error: {
    ...BROKEN_WORLD,
    label: "Not graded",
    meaning:
      "The final state could not be saved or graded, often because the world broke. It is not a verdict on the agent.",
  },
  interrupted: {
    label: "Interrupted",
    color: "bg-warn/14 text-warn",
    Icon: CirclePause,
    meaning: "The engine stopped before this attempt ended. Nobody graded it.",
  },
  needs_attention: {
    label: "Needs attention",
    color: "border-warn bg-background text-warn",
    Icon: TriangleAlert,
    meaning:
      "The engine could not confirm that everything was stopped and removed.",
  },
  cancelled: { label: "Cancelled", color: "bg-muted text-muted-foreground" },
};

export function isUnfinished(status: AttemptStatus): boolean {
  return status === "queued" || status === "running";
}

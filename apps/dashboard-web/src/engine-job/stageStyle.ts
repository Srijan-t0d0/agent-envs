import type { AttemptStage, PodPhase } from "@/client/types.gen.ts";

/** In the order they happen. */
export const STAGE_COLORS: Record<AttemptStage, string> = {
  Queue: "bg-stage-queue",
  "Start world": "bg-stage-start-world",
  "Prepare agent": "bg-stage-prepare-agent",
  "Agent works": "bg-stage-agent-works",
  Grade: "bg-stage-grade",
  "Clean up": "bg-stage-clean-up",
};

export const POD_PHASE_COLORS: Record<PodPhase, string> = {
  "Find a machine": "bg-pod-find-machine",
  "Pull the image": "bg-pod-pull-image",
  "Start the container": "bg-pod-start-container",
  "Become ready": "bg-pod-become-ready",
};

import { useCallback, useEffect, useState } from "react";

import type { Step } from "@/client/types.gen.ts";
import { currentRoute, rolloutHref } from "@/lib/route.ts";

import { findStepProblem } from "./stepProblem.ts";

const PLAY_INTERVAL_MS = 1200;

export type StepNavigation = {
  isPlaying: boolean;
  selectStep: (stepNumber: number) => void;
  moveBySteps: (stepChange: -1 | 1) => void;
  goToNextProblem: () => void;
  togglePlaying: () => void;
};

/**
 * Moves through a run by buttons, keys (← → space N) or playback. The address
 * holds the step, so it can be shared, and quick key presses all count. Anything
 * but playback itself stops the playback.
 */
export function useStepNavigation(steps: Step[]): StepNavigation {
  const [isPlaying, setIsPlaying] = useState(false);

  const goToStep = useCallback(
    (stepNumber: number) => {
      const route = currentRoute();
      if (route.page !== "rollout" || steps.length === 0) return;
      const nearestStep = Math.min(Math.max(stepNumber, 1), steps.length);
      window.location.replace(
        rolloutHref(route.jobId, route.trialName, {
          stepNumber: nearestStep,
          filter: route.filter,
        }),
      );
    },
    [steps],
  );

  const selectStep = useCallback(
    (stepNumber: number) => {
      setIsPlaying(false);
      goToStep(stepNumber);
    },
    [goToStep],
  );

  const moveBySteps = useCallback(
    (stepChange: -1 | 1) =>
      selectStep(stepInAddress(steps.length) + stepChange),
    [selectStep, steps],
  );

  const goToNextProblem = useCallback(() => {
    const stepNumber = stepInAddress(steps.length);
    const problemSteps = steps.filter(findStepProblem);
    const nextProblem =
      problemSteps.find((step) => step.number > stepNumber) ?? problemSteps[0];
    if (nextProblem) selectStep(nextProblem.number);
  }, [selectStep, steps]);

  const togglePlaying = useCallback(() => {
    const isAtEnd = stepInAddress(steps.length) >= steps.length;
    if (!isPlaying && isAtEnd) goToStep(1);
    setIsPlaying(!isPlaying);
  }, [goToStep, isPlaying, steps]);

  useEffect(() => {
    if (!isPlaying) return;
    const timer = window.setInterval(() => {
      const nextStep = stepInAddress(steps.length) + 1;
      if (nextStep > steps.length) setIsPlaying(false);
      else goToStep(nextStep);
    }, PLAY_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [goToStep, isPlaying, steps]);

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey)
        return;
      if (isUsedByFocusedControl(event)) return;
      const actionByKey: Record<string, () => void> = {
        ArrowLeft: () => moveBySteps(-1),
        ArrowRight: () => moveBySteps(1),
        " ": togglePlaying,
        n: goToNextProblem,
      };
      const runAction =
        actionByKey[
          event.key.length === 1 ? event.key.toLowerCase() : event.key
        ];
      if (!runAction) return;
      event.preventDefault();
      runAction();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [goToNextProblem, moveBySteps, togglePlaying]);

  return { isPlaying, selectStep, moveBySteps, goToNextProblem, togglePlaying };
}

function stepInAddress(stepCount: number): number {
  const route = currentRoute();
  return route.page === "rollout" ? Math.min(route.stepNumber, stepCount) : 1;
}

const ARROW_KEY_CONTROLS =
  "[role=tablist], [role=radiogroup], [role=separator]";

/**
 * Typing needs every key, some controls use the arrows, and buttons use space.
 * A step's own button is the exception: after clicking it, space should still play.
 */
function isUsedByFocusedControl(event: KeyboardEvent): boolean {
  const control = event.target;
  if (!(control instanceof HTMLElement)) return false;
  if (control.closest("input, textarea")) return true;
  if (event.key === " ")
    return !!control.closest("button:not([data-step-button]), a");
  return event.key.startsWith("Arrow") && !!control.closest(ARROW_KEY_CONTROLS);
}

import { useEffect, useRef } from "react";

import type { StepNavigation } from "./useStepNavigation.ts";

/**
 * While a run is in progress, moves on with it, but only for a reader who is at its
 * newest step. Somebody looking at an earlier one stays there.
 */
export function useFollowLatestStep(
  isRunning: boolean,
  stepCount: number,
  selectedStep: number,
  { selectStep }: StepNavigation,
): void {
  const previousCount = useRef(0);
  useEffect(() => {
    const wasAtNewest = selectedStep >= previousCount.current;
    const hasNewStep = stepCount > previousCount.current;
    const isFirstLoad = previousCount.current === 0;
    previousCount.current = stepCount;
    if (isRunning && hasNewStep && !isFirstLoad && wasAtNewest)
      selectStep(stepCount);
  }, [isRunning, stepCount, selectedStep, selectStep]);
}

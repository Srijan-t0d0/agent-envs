import { timeTicks } from "@/performance/axisTicks.ts";

const MOST_TIME_GAPS = 8;

/** The charts of a job share one time axis, so their left and right edges match. */
export const LABEL_WIDTH_PX = 96;
export const RIGHT_MARGIN_PX = 16;

export function jobTimeTicks(lastSecond: number): number[] {
  return timeTicks(lastSecond, MOST_TIME_GAPS);
}

export function toPercent(seconds: number, wholeSeconds: number): string {
  return `${(seconds / wholeSeconds) * 100}%`;
}

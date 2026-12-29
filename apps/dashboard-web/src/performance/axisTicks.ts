const TICK_GAPS = 5;
const TIME_STEPS = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600];

/** Round numbers from zero up to at least the highest value. */
export function amountTicks(highest: number): number[] {
  if (highest <= 0) return [0, 1];
  const roughStep = highest / TICK_GAPS;
  const magnitude = 10 ** Math.floor(Math.log10(roughStep));
  const step =
    [1, 2, 5, 10].find((factor) => factor * magnitude >= roughStep)! *
    magnitude;
  return multiplesOf(step, Math.ceil(highest / step));
}

/** Round moments from the start up to at most the last second. */
export function timeTicks(lastSecond: number, mostGaps: number): number[] {
  const step =
    TIME_STEPS.find((seconds) => lastSecond / seconds <= mostGaps) ??
    Math.ceil(lastSecond / mostGaps / 3600) * 3600;
  return multiplesOf(step, Math.floor(lastSecond / step));
}

/** Where something is on an axis, for a CSS position or width. */
export function toPercent(part: number, whole: number): string {
  return `${(part / whole) * 100}%`;
}

function multiplesOf(step: number, count: number): number[] {
  return Array.from({ length: count + 1 }, (_, index) => index * step);
}

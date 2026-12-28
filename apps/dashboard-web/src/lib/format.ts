import type { RecordedCost } from "@/client/types.gen.ts";

export function formatCost(usd: number | null): string {
  if (usd === null) return "not recorded";
  // One step can cost less than a hundredth of a cent.
  const decimals = usd < 0.01 ? 5 : usd < 1 ? 4 : 2;
  return `$${usd.toFixed(decimals)}`;
}

/** Says how many trials the total covers when that is not all of them. */
export function formatTotalCost(
  cost: RecordedCost,
  trialCount: number,
): string {
  const total = formatCost(cost.total_usd);
  if (cost.total_usd === null || cost.trials_with_cost === trialCount)
    return total;
  return `${total} (${cost.trials_with_cost} of ${trialCount} trials)`;
}

export function formatDuration(seconds: number | null): string {
  if (seconds === null) return "–";
  if (seconds < 60) return `${seconds.toFixed(1)} s`;
  const wholeSeconds = Math.round(seconds);
  return `${Math.floor(wholeSeconds / 60)} min ${wholeSeconds % 60} s`;
}

export function formatTime(time: string | null): string {
  if (time === null) return "–";
  return new Date(time).toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

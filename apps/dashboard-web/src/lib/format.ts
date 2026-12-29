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
  if (seconds < 1) return `${Math.round(seconds * 1000)} ms`;
  if (seconds < 60) return `${seconds.toFixed(1)} s`;
  const wholeSeconds = Math.round(seconds);
  return `${Math.floor(wholeSeconds / 60)} min ${wholeSeconds % 60} s`;
}

/** A whole second on a time axis, such as 45s or 1m 30s. */
export function formatMoment(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  const rest = seconds % 60;
  if (minutes === 0) return `${rest}s`;
  return rest === 0 ? `${minutes}m` : `${minutes}m ${rest}s`;
}

const SIZE_UNITS = ["B", "KB", "MB", "GB"];

export function formatBytes(bytes: number): string {
  const unit = Math.min(
    Math.floor(Math.log10(Math.max(bytes, 1)) / 3),
    SIZE_UNITS.length - 1,
  );
  const size = bytes / 1000 ** unit;
  return `${size.toFixed(size < 10 && unit > 1 ? 1 : 0)} ${SIZE_UNITS[unit]}`;
}

export function formatByteRate(bytesPerSecond: number): string {
  return `${formatBytes(bytesPerSecond)}/s`;
}

/** Short enough for a table: 1,284,697 becomes 1.3M. */
export function formatCount(count: number): string {
  return new Intl.NumberFormat("en", {
    notation: "compact",
    maximumFractionDigits: 1,
  }).format(count);
}

export function formatShare(share: number): string {
  const isTiny = share > 0 && share < 0.01;
  return `${(share * 100).toFixed(isTiny ? 1 : 0)}%`;
}

export function countOf(
  count: number,
  noun: string,
  plural = `${noun}s`,
): string {
  return `${count} ${count === 1 ? noun : plural}`;
}

export function formatTime(time: string | null): string {
  if (time === null) return "–";
  return new Date(time).toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

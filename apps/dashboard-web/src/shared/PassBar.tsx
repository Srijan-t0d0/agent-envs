import type { StatusCounts } from "@/client/types.gen.ts";

/** Passed, failed and ungraded as one bar, to compare tasks at a glance. */
export function PassBar({ counts }: { counts: StatusCounts }) {
  const ungraded = counts.trials - counts.graded;
  if (counts.trials === 0) return null;
  return (
    <span aria-hidden className="flex h-2 w-24 gap-px overflow-hidden rounded">
      <BarPart count={counts.passed} color="bg-good" />
      <BarPart count={counts.failed} color="bg-bad" />
      <BarPart count={ungraded} color="bg-muted-foreground/30" />
    </span>
  );
}

function BarPart({ count, color }: { count: number; color: string }) {
  return count > 0 && <span className={color} style={{ flexGrow: count }} />;
}

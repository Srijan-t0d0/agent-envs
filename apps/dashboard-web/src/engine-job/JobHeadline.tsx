import type { EngineJobReport } from "@/client/types.gen.ts";
import {
  countOf,
  formatCost,
  formatDuration,
  formatShare,
} from "@/lib/format.ts";

import { ColorKey } from "./ColorLegend.tsx";
import {
  countProgress,
  type JobProgress,
  type ProgressGroup,
} from "./jobProgress.ts";

const GROUP_STYLES: Record<ProgressGroup, { label: string; color: string }> = {
  passed: { label: "passed", color: "bg-good" },
  failed: { label: "failed", color: "bg-bad" },
  broken: { label: "broke, not counted as failed", color: "bg-warn" },
  cancelled: { label: "cancelled", color: "bg-muted-foreground" },
  running: { label: "running", color: "bg-series" },
  waiting: { label: "waiting", color: "bg-stage-queue" },
};
const GROUPS = Object.keys(GROUP_STYLES) as ProgressGroup[];
const MOSTLY_MEASURED = 0.9; // share of the job's time

/** The numbers a reader wants first: how it goes, how fast, and what it costs. */
export function JobHeadline({ job }: { job: EngineJobReport }) {
  const progress = countProgress(job.attempts);
  return (
    <section
      aria-label="Overview"
      className="grid gap-6 rounded-xl border p-4 lg:grid-cols-[2fr_3fr] lg:gap-8"
    >
      <Progress progress={progress} graded={job.graded} />
      <dl className="grid grid-cols-2 gap-4 sm:grid-cols-3">
        <Tile name="Running now" value={progress.running} />
        <Tile name="Most at once" value={job.most_running} />
        <Tile
          name="Graded per hour"
          value={
            job.graded_per_hour === null ? "–" : Math.round(job.graded_per_hour)
          }
          note={job.graded === 0 ? "nothing graded yet" : undefined}
        />
        <Tile
          name="Elapsed"
          value={job.window ? formatDuration(job.window.seconds) : "–"}
          note={job.window ? undefined : "nothing has started"}
        />
        <Tile
          name="Estimated cost"
          value={job.cost ? formatCost(job.cost.estimated_usd) : "–"}
          note={describeCost(job)}
        />
        <Tile
          name="Per graded attempt"
          value={
            job.cost?.usd_per_graded_attempt == null
              ? "–"
              : formatCost(job.cost.usd_per_graded_attempt)
          }
          note={job.cost ? "estimated" : undefined}
        />
      </dl>
    </section>
  );
}

type ProgressProps = { progress: JobProgress; graded: number };

function Progress({ progress, graded }: ProgressProps) {
  const shownGroups = GROUPS.filter((group) => progress[group] > 0);
  return (
    <div className="flex flex-col justify-between gap-4">
      <div>
        <p className="text-5xl font-semibold tracking-tight">
          {progress.passed}
          <span className="text-2xl font-normal text-muted-foreground">
            {" "}
            of {graded} graded passed
          </span>
        </p>
        <p className="mt-2 text-sm text-muted-foreground tabular-nums">
          {progress.finished} of {countOf(progress.total, "attempt")} finished
          {progress.retries > 0 &&
            `, with ${countOf(progress.retries, "retry", "retries")}`}
        </p>
      </div>
      <div className="space-y-2">
        <div aria-hidden className="flex h-3 gap-px overflow-hidden rounded">
          {shownGroups.map((group) => (
            <span
              key={group}
              className={`transition-[flex-grow] duration-500 motion-reduce:transition-none ${GROUP_STYLES[group].color}`}
              style={{ flexGrow: progress[group], flexBasis: 0 }}
            />
          ))}
        </div>
        <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
          {shownGroups.map((group) => (
            <li key={group}>
              <ColorKey color={GROUP_STYLES[group].color}>
                <span>
                  <span className="font-medium text-foreground tabular-nums">
                    {progress[group]}
                  </span>{" "}
                  {GROUP_STYLES[group].label}
                </span>
              </ColorKey>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

type TileProps = { name: string; value: string | number; note?: string };

function Tile({ name, value, note }: TileProps) {
  return (
    <div className="flex flex-col gap-1">
      <dt className="text-xs text-muted-foreground">{name}</dt>
      <dd className="space-y-1">
        <div className="text-2xl font-semibold whitespace-nowrap">{value}</div>
        {/* Keeps its line when empty, so that a note does not move the page. */}
        <div className="min-h-4 text-xs text-muted-foreground">{note}</div>
      </dd>
    </div>
  );
}

function describeCost({ cost, machines, window }: EngineJobReport): string {
  if (!cost) return machines ? "no prices were given" : "not measured";
  const measuredShare = window ? cost.measured_seconds / window.seconds : 1;
  const parts = [
    cost.is_shared ? "shared with another job" : "for machines and cluster",
  ];
  // While a job runs, the measurements are always a few seconds behind.
  if (!window?.is_running && measuredShare < MOSTLY_MEASURED)
    parts.push(`${formatShare(measuredShare)} of the time measured`);
  return parts.join(", ");
}

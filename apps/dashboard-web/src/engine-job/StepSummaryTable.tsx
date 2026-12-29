import type { StepSummary } from "@/client/types.gen.ts";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatDuration } from "@/lib/format.ts";

import { ColorKey } from "./ColorLegend.tsx";
import { STAGE_COLORS } from "./stageStyle.ts";
import { toPercent } from "@/performance/axisTicks.ts";

/** How long each step takes over a job's attempts. */
export function StepSummaryTable({ steps }: { steps: StepSummary[] }) {
  // The queue has no bar: a long wait would make every other bar a dot.
  const longestSeconds = Math.max(
    ...steps
      .filter(({ stage }) => stage !== "Queue")
      .map(({ slow_seconds }) => slow_seconds),
  );
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Stage</TableHead>
          <TableHead>Step</TableHead>
          <TableHead className="hidden w-1/3 md:table-cell">
            Median, up to the slowest tenth
          </TableHead>
          <TableHead className="text-right">Median</TableHead>
          <TableHead className="text-right">Slowest tenth</TableHead>
          <TableHead className="text-right">Attempts</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {steps.map((step, index) => (
          <TableRow key={`${step.stage}/${step.name}`}>
            <TableCell className="font-medium">
              {step.stage !== steps[index - 1]?.stage && (
                <ColorKey color={STAGE_COLORS[step.stage]}>
                  {step.stage}
                </ColorKey>
              )}
            </TableCell>
            <TableCell>{step.name}</TableCell>
            <TableCell className="hidden md:table-cell">
              {step.stage !== "Queue" && (
                <span className="relative block h-2">
                  <span
                    className={`absolute inset-y-0 left-0 rounded-r opacity-30 ${STAGE_COLORS[step.stage]}`}
                    style={{
                      width: toPercent(step.slow_seconds, longestSeconds),
                    }}
                  />
                  <span
                    className={`absolute inset-y-0 left-0 min-w-px rounded-r ${STAGE_COLORS[step.stage]}`}
                    style={{
                      width: toPercent(step.median_seconds, longestSeconds),
                    }}
                  />
                </span>
              )}
            </TableCell>
            <TableCell className="text-right tabular-nums">
              {formatDuration(step.median_seconds)}
            </TableCell>
            <TableCell className="text-right tabular-nums">
              {!step.is_percentile && (
                <span className="text-muted-foreground">slowest: </span>
              )}
              {formatDuration(step.slow_seconds)}
            </TableCell>
            <TableCell className="text-right tabular-nums">
              {step.attempts}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

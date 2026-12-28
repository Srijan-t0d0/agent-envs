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

/** How long each step takes over a job's attempts. */
export function StepSummaryTable({ steps }: { steps: StepSummary[] }) {
  // The queue has no bar: a long wait would make every other bar a dot.
  const longestSeconds = Math.max(
    ...steps
      .filter(({ stage }) => stage !== "Queue")
      .map(({ median_seconds }) => median_seconds),
  );
  return (
    <div className="overflow-hidden rounded-lg border">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Stage</TableHead>
            <TableHead>Step</TableHead>
            <TableHead className="text-right">Median</TableHead>
            <TableHead className="hidden w-48 md:table-cell">
              <span className="sr-only">Median as a bar</span>
            </TableHead>
            <TableHead className="text-right">Slowest tenth</TableHead>
            <TableHead className="text-right">Attempts</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {steps.map((step, index) => (
            <TableRow key={`${step.stage}/${step.name}`}>
              <TableCell className="font-medium">
                {step.stage !== steps[index - 1]?.stage && step.stage}
              </TableCell>
              <TableCell>{step.name}</TableCell>
              <TableCell className="text-right tabular-nums">
                {formatDuration(step.median_seconds)}
              </TableCell>
              <TableCell className="hidden md:table-cell">
                {step.stage !== "Queue" && (
                  <span
                    className="block h-2 min-w-px rounded-r bg-series"
                    style={{
                      width: `${(step.median_seconds / longestSeconds) * 100}%`,
                    }}
                  />
                )}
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
    </div>
  );
}

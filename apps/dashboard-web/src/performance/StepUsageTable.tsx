import type { Step, StepUsage } from "@/client/types.gen.ts";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { describeStep } from "@/entities/describeAction.ts";
import { formatBytes, formatDuration } from "@/lib/format.ts";

type StepUsageTableProps = {
  stepUsages: StepUsage[];
  steps: Step[];
  selectedStep: number | undefined;
  onSelectStep: (stepNumber: number) => void;
};

/** What the containers used during each of the agent's steps. */
export function StepUsageTable({
  stepUsages,
  steps,
  selectedStep,
  onSelectStep,
}: StepUsageTableProps) {
  return (
    <Table className="table-fixed">
      <TableHeader>
        <TableRow>
          <TableHead className="w-16">Step</TableHead>
          <TableHead>Action</TableHead>
          <TableHead className="w-24 text-right">Took</TableHead>
          <TableHead className="w-32 text-right">Processor time</TableHead>
          <TableHead className="w-28 text-right">Peak memory</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {stepUsages.map((usage) => (
          <TableRow
            key={usage.step}
            data-state={usage.step === selectedStep ? "selected" : undefined}
            className="tabular-nums"
          >
            <TableCell>
              <button
                type="button"
                className="underline underline-offset-2"
                onClick={() => onSelectStep(usage.step)}
              >
                {usage.step}
              </button>
            </TableCell>
            <TableCell className="truncate">
              {describeStep(steps[usage.step - 1])}
            </TableCell>
            <TableCell className="text-right">
              {formatDuration(usage.end_seconds - usage.start_seconds)}
            </TableCell>
            <TableCell className="text-right">
              {formatDuration(usage.cpu_seconds)}
            </TableCell>
            <TableCell className="text-right">
              {formatBytes(usage.peak_memory_bytes)}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

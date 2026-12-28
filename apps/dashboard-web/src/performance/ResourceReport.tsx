import { useState } from "react";

import type { ResourceUsage, Step } from "@/client/types.gen.ts";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatBytes, formatDuration } from "@/lib/format.ts";

import { NotRecorded } from "./ReportSection.tsx";
import { StepUsageTable } from "./StepUsageTable.tsx";
import { UsageChart } from "./UsageChart.tsx";

type ResourceReportProps = {
  resources: ResourceUsage | null;
  steps: Step[];
  selectedStep: number | undefined;
  onSelectStep: (stepNumber: number) => void;
};

export function ResourceReport({
  resources,
  steps,
  selectedStep,
  onSelectStep,
}: ResourceReportProps) {
  const [hoveredIndex, setHoveredIndex] = useState<number | null>(null);
  if (!resources)
    return (
      <NotRecorded>
        Not measured. Run the job with{" "}
        <code className="text-xs">--plugin run_recorder:RunRecorder</code> to
        record it.
      </NotRecorded>
    );
  const { samples } = resources;
  const sharedChartProps = {
    stepUsages: resources.steps,
    selectedStep,
    onSelectStep,
    hoveredIndex,
    onHover: setHoveredIndex,
  };
  return (
    <div className="space-y-4">
      <UsageChart
        title="Memory (RAM), all containers"
        points={samples.map((sample) => ({
          seconds: sample.seconds,
          value: sample.memory_bytes,
        }))}
        formatValue={formatBytes}
        {...sharedChartProps}
      />
      <UsageChart
        title="Processor (CPU) cores in use"
        points={samples.map((sample) => ({
          seconds: sample.seconds,
          value: sample.cpu_cores,
        }))}
        formatValue={formatCores}
        {...sharedChartProps}
      />
      {resources.steps.length > 0 ? (
        <StepUsageTable
          stepUsages={resources.steps}
          steps={steps}
          selectedStep={selectedStep}
          onSelectStep={onSelectStep}
        />
      ) : (
        <NotRecorded>
          This run did not save when its steps started, so usage cannot be split
          by step.
        </NotRecorded>
      )}
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Container</TableHead>
            <TableHead className="text-right">Peak memory</TableHead>
            <TableHead className="text-right">Processor time</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {resources.containers.map((container) => (
            <UsageRow
              key={container.name}
              name={container.name}
              memoryBytes={container.peak_memory_bytes}
              cpuSeconds={container.cpu_seconds}
            />
          ))}
          <UsageRow
            name="Together"
            memoryBytes={resources.peak_memory_bytes}
            cpuSeconds={resources.cpu_seconds}
          />
        </TableBody>
      </Table>
    </div>
  );
}

function UsageRow({
  name,
  memoryBytes,
  cpuSeconds,
}: {
  name: string;
  memoryBytes: number;
  cpuSeconds: number;
}) {
  return (
    <TableRow className="tabular-nums last:font-medium">
      <TableCell>{name}</TableCell>
      <TableCell className="text-right">{formatBytes(memoryBytes)}</TableCell>
      <TableCell className="text-right">{formatDuration(cpuSeconds)}</TableCell>
    </TableRow>
  );
}

function formatCores(cores: number): string {
  return cores.toFixed(2);
}

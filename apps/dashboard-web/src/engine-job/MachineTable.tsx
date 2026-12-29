import { useState } from "react";

import type {
  EngineJobReport,
  MachinePods,
  MachineReport,
} from "@/client/types.gen.ts";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatBytes, formatDuration } from "@/lib/format.ts";

import { toPercent } from "./timeAxis.ts";
import { UsageLine } from "./UsageLine.tsx";

type MachineTableProps = {
  report: MachineReport;
  machinePods: MachinePods[];
  lastSecond: number;
};

/** Each machine's CPU and memory on one time axis, and the pods it ran. */
export function MachineTable({
  report,
  machinePods,
  lastSecond,
}: MachineTableProps) {
  const [pointedSecond, setPointedSecond] = useState<number | null>(null);
  const pointedIndex =
    pointedSecond === null ? null : findNearest(report.seconds, pointedSecond);
  const podsByMachine = new Map(
    machinePods.map(({ machine, pods }) => [machine, pods]),
  );
  const mostPods = Math.max(...machinePods.map(({ pods }) => pods), 1);
  const lineProps = {
    seconds: report.seconds,
    lastSecond,
    pointedIndex,
    onPoint: setPointedSecond,
  };
  const computers = [
    ...report.machines.map((usage) => ({ usage, label: usage.name })),
    ...(report.engine_host
      ? [{ usage: report.engine_host, label: "Engine’s computer" }]
      : []),
  ];
  return (
    <Table className="min-w-160 table-fixed">
      <TableHeader>
        <TableRow>
          <TableHead className="w-36">Machine</TableHead>
          <TableHead>CPU</TableHead>
          <TableHead className="w-32 text-right">
            {describeMoment(report, pointedIndex)}
          </TableHead>
          <TableHead>Memory</TableHead>
          <TableHead className="w-36 text-right">
            {describeMoment(report, pointedIndex)}
          </TableHead>
          <TableHead className="w-32">Pods</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {computers.map(({ usage, label }) => (
          <TableRow key={label}>
            <TableCell>
              <div className="truncate font-medium" title={label}>
                {label}
              </div>
              <div className="text-xs text-muted-foreground">
                {usage.type ??
                  (usage === report.engine_host && "runs the agents")}
              </div>
            </TableCell>
            <TableCell>
              <UsageLine
                name={`CPU of ${label}`}
                values={usage.cpu_used_cores}
                top={usage.cpu_total_cores ?? findPeak(usage.cpu_used_cores)}
                {...lineProps}
              />
            </TableCell>
            <AmountCell
              values={usage.cpu_used_cores}
              size={usage.cpu_total_cores}
              pointedIndex={pointedIndex}
              format={(cores) => cores.toFixed(1)}
              formatSize={(cores) => `${cores} cores`}
            />
            <TableCell>
              <UsageLine
                name={`Memory of ${label}`}
                values={usage.memory_used_bytes}
                top={
                  usage.memory_total_bytes ?? findPeak(usage.memory_used_bytes)
                }
                {...lineProps}
              />
            </TableCell>
            <AmountCell
              values={usage.memory_used_bytes}
              size={usage.memory_total_bytes}
              pointedIndex={pointedIndex}
              format={formatBytes}
              formatSize={formatBytes}
            />
            <TableCell>
              {usage !== report.engine_host && (
                <PodCount
                  pods={podsByMachine.get(usage.name)}
                  mostPods={mostPods}
                />
              )}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

type AmountCellProps = {
  values: (number | null)[];
  size: number | null;
  pointedIndex: number | null;
  format: (value: number) => string;
  formatSize: (size: number) => string;
};

/** The peak or, while the reader points at a moment, the value then. */
function AmountCell({
  values,
  size,
  pointedIndex,
  format,
  formatSize,
}: AmountCellProps) {
  const isMeasured = values.some((value) => value !== null);
  const value =
    pointedIndex !== null
      ? values[pointedIndex]
      : isMeasured
        ? findPeak(values)
        : null;
  return (
    <TableCell className="text-right tabular-nums">
      <div className="font-medium">
        {value === null ? "not measured" : format(value)}
      </div>
      <div className="text-xs text-muted-foreground">
        {size === null ? "size not known" : `of ${formatSize(size)}`}
      </div>
    </TableCell>
  );
}

type PodCountProps = { pods: number | undefined; mostPods: number };

function PodCount({ pods, mostPods }: PodCountProps) {
  if (pods === undefined)
    return <span className="text-muted-foreground">none seen</span>;
  return (
    <span className="flex items-center gap-2 tabular-nums">
      <span className="flex-1">
        <span
          className="block h-2 min-w-px rounded-r bg-series"
          style={{ width: toPercent(pods, mostPods) }}
        />
      </span>
      <span className="w-8 text-right">{pods}</span>
    </span>
  );
}

function describeMoment(report: MachineReport, index: number | null): string {
  return index === null
    ? "Peak"
    : `At ${formatDuration(report.seconds[index])}`;
}

function findPeak(values: (number | null)[]): number {
  return Math.max(...values.map((value) => value ?? 0), 0);
}

function findNearest(seconds: number[], second: number): number {
  let nearest = 0;
  seconds.forEach((each, index) => {
    if (Math.abs(each - second) < Math.abs(seconds[nearest] - second))
      nearest = index;
  });
  return nearest;
}

/** Why there is no table: measured or not, and on what kind of machine. */
export function describeMachines({
  machines,
}: Pick<EngineJobReport, "machines">): string {
  if (!machines)
    return "Not measured: the engine saved no samples of this job.";
  if (machines.machines.length === 0)
    return "This job ran on the engine’s own computer.";
  return "Each line is drawn against the machine’s full size. Point at one to compare a moment.";
}

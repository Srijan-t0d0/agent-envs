import { useState } from "react";

import type {
  ComputerUsage,
  MachinePods,
  MachineReport,
} from "@/client/types.gen.ts";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { toPercent } from "@/performance/axisTicks.ts";
import { NotRecorded } from "@/performance/ReportSection.tsx";
import {
  findPeak,
  type UsageCell,
  type UsageRow,
  UsageTable,
} from "@/performance/UsageTable.tsx";

import { findMeasure, MACHINE_VIEWS } from "./machineViews.ts";

type MachineUsageProps = {
  report: MachineReport;
  machinePods: MachinePods[];
  lastSecond: number;
};

/** What each machine did over the job's time, and how many pods it ran. */
export function MachineUsage({
  report,
  machinePods,
  lastSecond,
}: MachineUsageProps) {
  const [view, setView] = useState(Object.keys(MACHINE_VIEWS)[0]);
  const { columns, scale } = MACHINE_VIEWS[view];
  const computers = [
    ...report.machines,
    ...(report.engine_host ? [report.engine_host] : []),
  ];
  // Machines share a scale where they have no size, so that they can be compared.
  const sharedTops = columns.map(
    ({ measure, top }) =>
      top ??
      Math.max(
        ...computers.map(
          (each) => findPeak(findMeasure(each, measure)?.values ?? []) ?? 0,
        ),
      ),
  );
  const describeCells = (computer: ComputerUsage): (UsageCell | null)[] =>
    columns.map(({ measure, format, formatSize = format }, index) => {
      const found = findMeasure(computer, measure);
      if (!found) return null;
      return {
        values: found.values,
        top: found.size ?? (sharedTops[index] || 1),
        note: found.size === null ? undefined : `of ${formatSize(found.size)}`,
      };
    });
  const mostPods = Math.max(...machinePods.map(({ pods }) => pods), 1);
  const rows: UsageRow[] = report.machines.map((machine) => ({
    name: machine.name,
    description: machine.type,
    cells: describeCells(machine),
    ending: (
      <PodCount
        pods={machinePods.find((each) => each.machine === machine.name)?.pods}
        mostPods={mostPods}
      />
    ),
  }));
  if (report.engine_host)
    rows.push({
      name: "Engine’s computer",
      description: "runs the agents",
      cells: describeCells(report.engine_host),
    });
  const measuredRows = rows.filter(({ cells }) => cells.some(Boolean));
  return (
    <div className="space-y-2">
      <ToggleGroup
        type="single"
        size="sm"
        variant="outline"
        spacing={1}
        className="flex-wrap"
        aria-label="Show for each machine"
        value={view}
        onValueChange={(chosen) => chosen && setView(chosen)}
      >
        {Object.keys(MACHINE_VIEWS).map((name) => (
          <ToggleGroupItem key={name} value={name}>
            {name}
          </ToggleGroupItem>
        ))}
      </ToggleGroup>
      {measuredRows.length === 0 ? (
        <NotRecorded>Not measured in this job.</NotRecorded>
      ) : (
        <>
          <UsageTable
            heading="Machine"
            columns={columns}
            endingHeading={report.machines.length > 0 ? "Pods" : undefined}
            rows={measuredRows}
            seconds={report.seconds}
            lastSecond={lastSecond}
          />
          <p className="text-xs text-muted-foreground">{scale}</p>
        </>
      )}
    </div>
  );
}

type PodCountProps = { pods: number | undefined; mostPods: number };

function PodCount({ pods, mostPods }: PodCountProps) {
  if (pods === undefined)
    return <span className="text-xs text-muted-foreground">none seen</span>;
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

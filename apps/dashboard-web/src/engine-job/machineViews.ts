import type {
  ComputerUsage,
  MachineMeasure,
  MachineReport,
  MeasureOverTime,
} from "@/client/types.gen.ts";
import {
  formatByteRate,
  formatBytes,
  formatDuration,
  formatShare,
} from "@/lib/format.ts";
import type { UsageColumn } from "@/performance/UsageTable.tsx";

type MeasureColumn = UsageColumn & {
  measure: MachineMeasure;
  /** The top of the line when a machine has no size of its own. */
  top?: number;
  /** For a size that is written differently from an amount. */
  formatSize?: (size: number) => string;
};

const WAITING_COLUMNS: MeasureColumn[] = [
  waitingColumn("cpu_waiting_share", "For the CPU"),
  waitingColumn("memory_waiting_share", "For memory"),
  waitingColumn("disk_waiting_share", "For the disk"),
];

type MachineView = {
  columns: MeasureColumn[];
  /** What the top edge of the lines stands for. */
  scale: string;
};

/** What a reader can compare at once. Everything together would be a wall of charts. */
export const MACHINE_VIEWS: Record<string, MachineView> = {
  "CPU and memory": {
    columns: [
      {
        measure: "cpu_used_cores",
        title: "CPU",
        format: formatCores,
        formatSize: (cores) => `${cores} cores`,
      },
      { measure: "memory_used_bytes", title: "Memory", format: formatBytes },
    ],
    scale: "The top of each line is the full size of its machine.",
  },
  Waiting: {
    columns: WAITING_COLUMNS,
    scale:
      "The share of the time in which some work had to wait. The top of each line is 100%.",
  },
  Network: {
    columns: [
      {
        measure: "network_received_bytes_per_second",
        title: "Received",
        format: formatByteRate,
      },
      {
        measure: "network_sent_bytes_per_second",
        title: "Sent",
        format: formatByteRate,
      },
    ],
    scale: "The top of each column is the highest speed of any machine.",
  },
  Disk: {
    columns: [
      {
        measure: "disk_read_bytes_per_second",
        title: "Read",
        format: formatByteRate,
      },
      {
        measure: "disk_written_bytes_per_second",
        title: "Written",
        format: formatByteRate,
      },
      { measure: "disk_used_bytes", title: "Used", format: formatBytes },
    ],
    scale:
      "The top is the highest speed of any machine or, for the used space, the size of the disk.",
  },
};

export function findMeasure(
  computer: ComputerUsage,
  measure: MachineMeasure,
): MeasureOverTime | undefined {
  return computer.measures.find((each) => each.measure === measure);
}

/** The clearest sign of an overloaded machine, in one sentence. */
export function describeLongestWait(report: MachineReport): string | null {
  const waits = report.machines.flatMap((machine) =>
    WAITING_COLUMNS.flatMap(({ measure, title }) =>
      (findMeasure(machine, measure)?.values ?? []).map((share, index) => ({
        machine: machine.name,
        title,
        share: share ?? 0,
        second: report.seconds[index],
      })),
    ),
  );
  if (waits.length === 0) return null;
  const longest = waits.reduce((most, wait) =>
    wait.share > most.share ? wait : most,
  );
  return `The longest wait was ${longest.title.toLowerCase().replace("cpu", "CPU")}: ${formatShare(longest.share)} of the time on ${longest.machine}, after ${formatDuration(longest.second)}.`;
}

function waitingColumn(measure: MachineMeasure, title: string): MeasureColumn {
  return { measure, title, format: formatShare, top: 1 };
}

function formatCores(cores: number): string {
  return cores.toFixed(1);
}

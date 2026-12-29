import type {
  PodPhase,
  PodReport,
  ServicePods,
  SlowPod,
  TypicalTime,
} from "@/client/types.gen.ts";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatDuration } from "@/lib/format.ts";
import { attemptHref } from "@/lib/route.ts";
import { SectionLabel } from "@/shared/Labels.tsx";

import { POD_PHASE_COLORS } from "./stageStyle.ts";
import { toPercent } from "@/performance/axisTicks.ts";

const PHASES = Object.keys(POD_PHASE_COLORS) as PodPhase[];

/** How long pods took to become ready, by service and for the slowest ones. */
export function PodTables({ pods }: { pods: PodReport }) {
  return (
    <div className="space-y-6">
      <ServiceTable services={pods.services} />
      {pods.slowest.length > 0 && <SlowestPodTable pods={pods.slowest} />}
    </div>
  );
}

function ServiceTable({ services }: { services: ServicePods[] }) {
  const longestSeconds = Math.max(
    ...services.map(({ phases }) => addSeconds(readAverages(phases))),
  );
  return (
    <div className="space-y-2">
      <SectionLabel>
        By service: the median, and the slowest tenth in grey
      </SectionLabel>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Service</TableHead>
            <TableHead className="text-right">Pods</TableHead>
            <TableHead className="w-1/4 min-w-32">Average</TableHead>
            {PHASES.map((phase) => (
              <TableHead key={phase} className="text-right">
                {phase}
              </TableHead>
            ))}
            <TableHead className="text-right">Until ready</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {services.map((service) => (
            <TableRow key={service.service}>
              <TableCell className="font-medium">{service.service}</TableCell>
              <TableCell className="text-right tabular-nums">
                {service.pods}
                {service.pods_not_ready > 0 && (
                  <div className="text-xs text-warn">
                    {service.pods_not_ready} never ready
                  </div>
                )}
              </TableCell>
              <TableCell>
                <PhaseBar
                  phases={readAverages(service.phases)}
                  wholeSeconds={longestSeconds}
                />
              </TableCell>
              {service.phases.map(({ phase, time }) => (
                <TypicalTimeCell
                  key={phase}
                  time={time}
                  nameOfZero={
                    phase === "Pull the image" ? "already there" : undefined
                  }
                />
              ))}
              <TypicalTimeCell time={service.until_ready} isStrong />
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

function SlowestPodTable({ pods }: { pods: SlowPod[] }) {
  const longestSeconds = Math.max(
    ...pods.map(({ phases }) => addSeconds(phases)),
  );
  return (
    <div className="space-y-2">
      <SectionLabel>The slowest pods</SectionLabel>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Service</TableHead>
            <TableHead>Attempt</TableHead>
            <TableHead>Machine</TableHead>
            <TableHead className="w-1/2 min-w-32">
              <span className="sr-only">Phases</span>
            </TableHead>
            <TableHead className="text-right">Until ready</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {pods.map((pod) => (
            <TableRow key={`${pod.attempt_id}/${pod.service}`}>
              <TableCell className="font-medium">{pod.service}</TableCell>
              <TableCell className="font-mono text-xs">
                <a
                  className="hover:underline"
                  href={attemptHref(pod.attempt_id)}
                >
                  {pod.attempt_id.slice(0, 8)}
                </a>
              </TableCell>
              <TableCell className="text-muted-foreground">
                {pod.machine ?? "not recorded"}
              </TableCell>
              <TableCell>
                <PhaseBar phases={pod.phases} wholeSeconds={longestSeconds} />
              </TableCell>
              <TableCell className="text-right tabular-nums">
                {formatDuration(pod.ready_seconds)}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

type TypicalTimeCellProps = {
  time: TypicalTime | null;
  isStrong?: boolean;
  /** Kubernetes gives whole seconds, so its 0 means less than one. */
  nameOfZero?: string;
};

function TypicalTimeCell({
  time,
  isStrong = false,
  nameOfZero = "< 1 s",
}: TypicalTimeCellProps) {
  const describe = (seconds: number) =>
    seconds === 0 ? nameOfZero : formatDuration(seconds);
  if (!time)
    return (
      <TableCell className="text-right text-muted-foreground">
        not reported
      </TableCell>
    );
  return (
    <TableCell className="text-right tabular-nums">
      <div className={isStrong ? "font-medium" : ""}>
        {describe(time.median_seconds)}
      </div>
      <div className="text-xs text-muted-foreground">
        {!time.is_percentile && "slowest "}
        {describe(time.slow_seconds)}
      </div>
    </TableCell>
  );
}

type PhaseSeconds = { phase: PodPhase; seconds: number | null };
type PhaseBarProps = { phases: PhaseSeconds[]; wholeSeconds: number };

function PhaseBar({ phases, wholeSeconds }: PhaseBarProps) {
  const known = phases.filter(({ seconds }) => seconds !== null && seconds > 0);
  return (
    <span
      role="img"
      aria-label={known
        .map(({ phase, seconds }) => `${phase} ${formatDuration(seconds)}`)
        .join(", ")}
      className="flex h-3"
    >
      {known.map(({ phase, seconds }) => (
        <span
          key={phase}
          title={`${phase}: ${formatDuration(seconds)}`}
          className={`min-w-px border-r-2 border-background last:rounded-r last:border-r-0 ${POD_PHASE_COLORS[phase]}`}
          style={{ width: toPercent(seconds ?? 0, wholeSeconds) }}
        />
      ))}
    </span>
  );
}

function readAverages(phases: ServicePods["phases"]): PhaseSeconds[] {
  return phases.map(({ phase, average_seconds }) => ({
    phase,
    seconds: average_seconds,
  }));
}

function addSeconds(phases: PhaseSeconds[]): number {
  return phases.reduce((total, { seconds }) => total + (seconds ?? 0), 0);
}

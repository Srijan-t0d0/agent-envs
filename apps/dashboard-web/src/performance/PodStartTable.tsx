import type { PodStart } from "@/client/types.gen.ts";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatDuration } from "@/lib/format.ts";
import { SectionLabel } from "@/shared/Labels.tsx";

/** How each pod started, as Kubernetes reports it. */
export function PodStartTable({ pods }: { pods: PodStart[] }) {
  return (
    <section className="space-y-2">
      <SectionLabel>Pods, after each was created</SectionLabel>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Pod</TableHead>
            <TableHead className="text-right">Machine found</TableHead>
            <TableHead className="text-right">Image pull took</TableHead>
            <TableHead className="text-right">Container started</TableHead>
            <TableHead className="text-right">Ready</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {pods.map((pod) => (
            <TableRow key={pod.pod} className="text-right tabular-nums">
              <TableCell className="text-left">{pod.pod}</TableCell>
              <TableCell>{describeMoment(pod.machine_found_seconds)}</TableCell>
              <TableCell>{describePull(pod.pull_seconds)}</TableCell>
              <TableCell>
                {describeMoment(pod.container_started_seconds)}
              </TableCell>
              <TableCell>{describeMoment(pod.ready_seconds)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <p className="text-xs text-muted-foreground">
        Kubernetes gives these times in whole seconds, so each can be up to a
        second off. Only the pull is more exact.
      </p>
    </section>
  );
}

function describeMoment(seconds: number | null): string {
  return seconds === null ? "not reported" : `${seconds} s`;
}

function describePull(seconds: number | null): string {
  if (seconds === null) return "not reported";
  return seconds === 0 ? "already there" : formatDuration(seconds);
}

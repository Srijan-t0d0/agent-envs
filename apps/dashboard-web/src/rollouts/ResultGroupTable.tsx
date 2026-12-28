import type { ResultGroup } from "@/client/types.gen.ts";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatDuration, formatTotalCost } from "@/lib/format.ts";
import { PassCount } from "@/shared/StatusBadges.tsx";

export function ResultGroupTable({ groups }: { groups: ResultGroup[] }) {
  return (
    <div className="overflow-hidden rounded-lg border">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Task</TableHead>
            <TableHead>Agent</TableHead>
            <TableHead>Model</TableHead>
            <TableHead>Passed</TableHead>
            <TableHead>Median turns</TableHead>
            <TableHead>Median time</TableHead>
            <TableHead>Cost</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {groups.map((group) => (
            <TableRow
              key={JSON.stringify([group.task, group.agent, group.model])}
            >
              <TableCell className="font-medium">{group.task}</TableCell>
              <TableCell>{group.agent}</TableCell>
              <TableCell>{group.model ?? "–"}</TableCell>
              <TableCell>
                <PassCount counts={group.counts} />
              </TableCell>
              <TableCell className="text-muted-foreground tabular-nums">
                {group.median_turns ?? "–"}
              </TableCell>
              <TableCell className="text-muted-foreground tabular-nums">
                {formatDuration(group.median_duration_seconds)}
              </TableCell>
              <TableCell className="text-muted-foreground tabular-nums">
                {formatTotalCost(group.cost, group.counts.trials)}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

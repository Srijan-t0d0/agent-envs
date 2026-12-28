import type { ToolLatency } from "@/client/types.gen.ts";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatDuration } from "@/lib/format.ts";

import { NotRecorded } from "./ReportSection.tsx";

export function ToolLatencyTable({ tools }: { tools: ToolLatency[] }) {
  if (tools.length === 0)
    return (
      <NotRecorded>No time was saved for individual tool calls.</NotRecorded>
    );
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Tool</TableHead>
          <TableHead className="text-right">Calls</TableHead>
          <TableHead className="text-right">Median</TableHead>
          <TableHead className="text-right">Slowest</TableHead>
          <TableHead className="text-right">Total</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {tools.map((tool) => (
          <TableRow key={tool.tool_name} className="tabular-nums">
            <TableCell className="font-mono text-xs">
              {tool.tool_name}
            </TableCell>
            <TableCell className="text-right">{tool.count}</TableCell>
            {[
              tool.median_seconds,
              tool.slowest_seconds,
              tool.total_seconds,
            ].map((seconds, column) => (
              <TableCell key={column} className="text-right">
                {formatDuration(seconds)}
              </TableCell>
            ))}
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

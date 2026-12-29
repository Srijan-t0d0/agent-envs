import type { ReactNode } from "react";

import type { JobNetwork } from "@/client/types.gen.ts";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatBytes } from "@/lib/format.ts";
import { attemptHref } from "@/lib/route.ts";
import { toPercent } from "@/performance/axisTicks.ts";
import { SectionLabel } from "@/shared/Labels.tsx";

/** Which services and which attempts used the network most. */
export function NetworkTables({ network }: { network: JobNetwork }) {
  return (
    <div className="grid gap-x-8 gap-y-6 lg:grid-cols-2">
      <TrafficTable
        title="Network by service"
        heading="Service"
        rows={network.services.map((traffic) => ({
          key: traffic.service,
          name: <span className="font-medium">{traffic.service}</span>,
          received: traffic.received_bytes,
          sent: traffic.sent_bytes,
        }))}
      />
      <TrafficTable
        title="The attempts with the most network use"
        heading="Attempt"
        rows={network.busiest_attempts.map((traffic) => ({
          key: traffic.attempt_id,
          name: (
            <a
              className="font-mono text-xs hover:underline"
              href={attemptHref(traffic.attempt_id)}
            >
              {traffic.attempt_id.slice(0, 8)}
            </a>
          ),
          received: traffic.received_bytes,
          sent: traffic.sent_bytes,
        }))}
      />
    </div>
  );
}

type TrafficRow = {
  key: string;
  name: ReactNode;
  received: number | null;
  sent: number | null;
};

type TrafficTableProps = {
  title: string;
  heading: string;
  rows: TrafficRow[];
};

function TrafficTable({ title, heading, rows }: TrafficTableProps) {
  const addDirections = ({ received, sent }: TrafficRow) =>
    (received ?? 0) + (sent ?? 0);
  const most = Math.max(...rows.map(addDirections), 1);
  return (
    <div className="min-w-0 space-y-2">
      <SectionLabel>{title}</SectionLabel>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>{heading}</TableHead>
            <TableHead className="w-1/3">Together</TableHead>
            <TableHead className="text-right">Received</TableHead>
            <TableHead className="text-right">Sent</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((row) => (
            <TableRow key={row.key}>
              <TableCell>{row.name}</TableCell>
              <TableCell>
                <span
                  className="block h-2 min-w-px rounded-r bg-series"
                  style={{ width: toPercent(addDirections(row), most) }}
                />
              </TableCell>
              <TableCell className="text-right tabular-nums">
                {describeBytes(row.received)}
              </TableCell>
              <TableCell className="text-right tabular-nums">
                {describeBytes(row.sent)}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

function describeBytes(bytes: number | null): string {
  return bytes === null ? "not measured" : formatBytes(bytes);
}

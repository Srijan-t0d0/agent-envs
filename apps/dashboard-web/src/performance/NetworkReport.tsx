import type { NetworkUse } from "@/client/types.gen.ts";
import { formatByteRate, formatBytes } from "@/lib/format.ts";

import { NotRecorded } from "./ReportSection.tsx";
import { findPeak, type UsageCell, UsageTable } from "./UsageTable.tsx";

const COLUMNS = [
  { title: "Received", format: formatByteRate },
  { title: "Sent", format: formatByteRate },
];

/** How fast each service of a run received and sent, over time. */
export function NetworkReport({ network }: { network: NetworkUse | null }) {
  if (!network) return <NotRecorded>Network: not measured.</NotRecorded>;
  const { seconds, services } = network;
  const most = Math.max(
    ...services.flatMap((service) => [
      findPeak(service.received_bytes_per_second) ?? 0,
      findPeak(service.sent_bytes_per_second) ?? 0,
    ]),
    1,
  );
  const describeCell = (
    values: (number | null)[],
    totalBytes: number | null,
  ): UsageCell | null =>
    totalBytes === null
      ? null
      : { values, top: most, note: `${formatBytes(totalBytes)} in all` };
  return (
    <UsageTable
      heading="Network"
      columns={COLUMNS}
      rows={services.map((service) => ({
        name: service.service,
        cells: [
          describeCell(
            service.received_bytes_per_second,
            service.received_bytes,
          ),
          describeCell(service.sent_bytes_per_second, service.sent_bytes),
        ],
      }))}
      seconds={seconds}
      lastSecond={Math.max(seconds[seconds.length - 1], 1)}
    />
  );
}

import type { Performance } from "@/client/types.gen.ts";
import { formatDuration, formatShare } from "@/lib/format.ts";

import { NotRecorded } from "./ReportSection.tsx";

const AGENT_STAGE = "Agent works";

type TimeRow = {
  name: string;
  seconds: number;
  isPart: boolean;
  note?: string;
};

/** The stages of a run, with the agent's own time split into model and tools. */
export function TimeBreakdown({ performance }: { performance: Performance }) {
  const { stages, model_latency: model, tool_latency: tools } = performance;
  const rows = stages.flatMap(({ name, seconds }): TimeRow[] => {
    const stage = { name, seconds, isPart: false };
    return name === AGENT_STAGE ? [stage, ...agentParts(performance)] : [stage];
  });
  if (rows.length === 0) rows.push(...agentParts(performance));
  if (rows.length === 0 && !model && !tools)
    return <NotRecorded>No times were saved for this run.</NotRecorded>;
  const totalSeconds = stages.reduce((sum, { seconds }) => sum + seconds, 0);
  const longest = Math.max(...rows.map(({ seconds }) => seconds));
  return (
    <table className="w-full text-sm">
      <tbody>
        {rows.map(({ name, seconds, isPart, note }) => (
          <tr key={name}>
            <th
              scope="row"
              className={`w-44 py-1 text-left font-normal ${isPart ? "pl-4 text-muted-foreground" : ""}`}
            >
              {name}
            </th>
            <td className="w-24 pr-3 text-right tabular-nums">
              {formatDuration(seconds)}
            </td>
            <td title={totalSeconds ? formatShare(seconds / totalSeconds) : ""}>
              <span
                className={`block h-2 min-w-px rounded-r ${isPart ? "bg-series/50" : "bg-series"}`}
                style={{ width: `${(seconds / longest) * 100}%` }}
              />
            </td>
            <td className="w-64 pl-3 text-xs text-muted-foreground">{note}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function agentParts({
  model_latency: model,
  tool_latency: tools,
}: Performance): TimeRow[] {
  return [
    { name: "Waiting for the model", latency: model },
    { name: "Running tools", latency: tools },
  ].flatMap(({ name, latency }) =>
    latency
      ? [
          {
            name,
            seconds: latency.total_seconds,
            isPart: true,
            note: `median ${formatDuration(latency.median_seconds)}, slowest ${formatDuration(latency.slowest_seconds)}`,
          },
        ]
      : [],
  );
}

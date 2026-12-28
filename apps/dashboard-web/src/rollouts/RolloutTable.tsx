import type { Rollout, TrialStatus } from "@/client/types.gen.ts";
import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  countOf,
  formatCost,
  formatCount,
  formatDuration,
} from "@/lib/format.ts";
import { type RolloutFilter, jobHref, rolloutHref } from "@/lib/route.ts";
import { TrialStatusBadge } from "@/shared/StatusBadges.tsx";

import { RolloutCause } from "./RolloutCause.tsx";
import { selectRollouts } from "./rolloutFilter.ts";

const DIAGNOSED_STATUSES: TrialStatus[] = ["failed", "no_result"];

type RolloutTableProps = { rollouts: Rollout[]; filter: RolloutFilter };

export function RolloutTable({ rollouts, filter }: RolloutTableProps) {
  return (
    <div className="overflow-hidden rounded-lg border">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Rollout</TableHead>
            <TableHead>Agent</TableHead>
            <TableHead>Status</TableHead>
            <TableHead>What to look into</TableHead>
            <TableHead>Cost</TableHead>
            <TableHead>Time</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {selectRollouts(rollouts, filter).map((rollout) => (
            <TableRow key={`${rollout.job_id}/${rollout.name}`}>
              <TableCell className="max-w-64">
                <a
                  className="block truncate font-medium hover:underline"
                  href={rolloutHref(rollout.job_id, rollout.name, { filter })}
                >
                  {rollout.name}
                </a>
                <a
                  className="block truncate text-xs text-muted-foreground hover:underline"
                  href={jobHref(rollout.job_id)}
                >
                  in {rollout.job_name}
                </a>
              </TableCell>
              <TableCell className="max-w-48">
                <div className="truncate">{rollout.agent}</div>
                <div
                  className="truncate text-xs text-muted-foreground"
                  title={rollout.script ?? rollout.model ?? undefined}
                >
                  {rollout.script ? `script: ${rollout.script}` : rollout.model}
                </div>
              </TableCell>
              <TableCell>
                <TrialStatusBadge
                  status={rollout.status}
                  stage={rollout.stage}
                />
              </TableCell>
              <TableCell>
                <Finding rollout={rollout} />
              </TableCell>
              <TableCell className="text-muted-foreground tabular-nums">
                {rollout.cost_usd === null ? "–" : formatCost(rollout.cost_usd)}
                {rollout.tokens && (
                  <div className="text-xs">
                    {formatCount(rollout.tokens.input + rollout.tokens.output)}{" "}
                    tokens
                  </div>
                )}
              </TableCell>
              <TableCell className="text-muted-foreground tabular-nums">
                {formatDuration(rollout.duration_seconds)}
                {rollout.turns !== null && (
                  <div className="text-xs">
                    {countOf(rollout.turns, "turn")}
                  </div>
                )}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

/** A check that ended as it should needs no diagnosis, even though it "failed". */
function Finding({ rollout }: { rollout: Rollout }) {
  if (rollout.was_expected === true)
    return <span className="text-muted-foreground">As expected</span>;
  if (rollout.was_expected === false)
    return <Badge className="bg-bad/12 text-bad">Not as expected</Badge>;
  if (!DIAGNOSED_STATUSES.includes(rollout.status)) return null;
  return <RolloutCause jobId={rollout.job_id} trialName={rollout.name} />;
}

import type { AttemptSummary } from "@/client/types.gen.ts";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatCost, formatDuration, formatTime } from "@/lib/format.ts";
import { attemptHref, engineJobHref } from "@/lib/route.ts";

import { AttemptActions } from "./AttemptActions.tsx";
import { describeActor, measureDuration } from "./attemptFacts.ts";
import { AttemptStatusBadge } from "./AttemptStatusBadge.tsx";

type AttemptTableProps = {
  attempts: AttemptSummary[];
  /** Called after an attempt was cancelled or queued again. */
  onChange: () => void;
};

export function AttemptTable({ attempts, onChange }: AttemptTableProps) {
  return (
    <div className="overflow-hidden rounded-lg border">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Task</TableHead>
            <TableHead>Agent</TableHead>
            <TableHead>Job</TableHead>
            <TableHead>Status</TableHead>
            <TableHead>Started</TableHead>
            <TableHead>Duration</TableHead>
            <TableHead>Cost</TableHead>
            <TableHead>Reward</TableHead>
            <TableHead>
              <span className="sr-only">Actions</span>
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {attempts.map((attempt) => (
            <AttemptRow
              key={attempt.id}
              attempt={attempt}
              onChange={onChange}
            />
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

type AttemptRowProps = { attempt: AttemptSummary; onChange: () => void };

function AttemptRow({ attempt, onChange }: AttemptRowProps) {
  return (
    <TableRow>
      <TableCell className="max-w-32 sm:max-w-64">
        <a
          className="block truncate font-medium hover:underline"
          href={attemptHref(attempt.id)}
        >
          {attempt.task}
        </a>
        <div className="truncate text-xs text-muted-foreground">
          <span className="font-mono">{attempt.id.slice(0, 8)}</span>
          {attempt.retry_of && " · retry"}
        </div>
      </TableCell>
      <TableCell className="max-w-20 sm:max-w-48">
        <div className="truncate">{attempt.agent}</div>
        <div className="truncate text-xs text-muted-foreground">
          {describeActor(attempt)}
        </div>
      </TableCell>
      <TableCell className="font-mono text-xs">
        <a className="hover:underline" href={engineJobHref(attempt.job_id)}>
          {attempt.job_id.slice(0, 8)}
        </a>
      </TableCell>
      <TableCell>
        <AttemptStatusBadge attempt={attempt} />
      </TableCell>
      <TableCell className="text-muted-foreground">
        {formatTime(attempt.started_at)}
      </TableCell>
      <TableCell className="text-muted-foreground tabular-nums">
        {formatDuration(measureDuration(attempt))}
      </TableCell>
      <TableCell className="text-muted-foreground tabular-nums">
        {attempt.cost_usd === null ? "–" : formatCost(attempt.cost_usd)}
      </TableCell>
      <TableCell className="tabular-nums">{attempt.reward ?? "–"}</TableCell>
      <TableCell className="text-right">
        <AttemptActions
          attempt={attempt}
          onCancelled={onChange}
          onRetried={onChange}
        />
      </TableCell>
    </TableRow>
  );
}

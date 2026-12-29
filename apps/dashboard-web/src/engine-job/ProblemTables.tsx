import type {
  AttemptProblem,
  AttemptSummary,
  WarningGroup,
} from "@/client/types.gen.ts";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { AttemptStatusBadge } from "@/engine/AttemptStatusBadge.tsx";
import { attemptHref } from "@/lib/route.ts";

export function WarningTable({ warnings }: { warnings: WarningGroup[] }) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Kubernetes warning</TableHead>
          <TableHead className="text-right">Times</TableHead>
          <TableHead className="text-right">Attempts</TableHead>
          <TableHead>Latest message</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {warnings.map((warning) => (
          <TableRow key={warning.reason}>
            <TableCell className="font-medium">{warning.reason}</TableCell>
            <TableCell className="text-right tabular-nums">
              {warning.count}
            </TableCell>
            <TableCell className="text-right tabular-nums">
              {warning.attempts || "–"}
            </TableCell>
            <TableCell className="min-w-64 whitespace-normal">
              <div className="line-clamp-2" title={warning.latest_message}>
                {warning.latest_message}
              </div>
              <div className="text-xs text-muted-foreground">
                {warning.objects.join(", ")}
              </div>
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

type AttemptProblemTableProps = {
  problems: AttemptProblem[];
  attempts: AttemptSummary[];
};

/** Attempts that broke or were run again, and what became of the retry. */
export function AttemptProblemTable({
  problems,
  attempts,
}: AttemptProblemTableProps) {
  const attemptsById = new Map(attempts.map((each) => [each.id, each]));
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Attempt</TableHead>
          <TableHead>Ended as</TableHead>
          <TableHead>Why</TableHead>
          <TableHead>Retry</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {problems.map(({ attempt_id, problem, retried_as }) => {
          const attempt = attemptsById.get(attempt_id);
          const retry = retried_as && attemptsById.get(retried_as);
          return (
            <TableRow key={attempt_id}>
              <TableCell>
                <AttemptLink attemptId={attempt_id} />
              </TableCell>
              <TableCell>
                {attempt && <AttemptStatusBadge attempt={attempt} />}
              </TableCell>
              <TableCell className="min-w-64 whitespace-normal text-muted-foreground">
                {problem ?? "–"}
              </TableCell>
              <TableCell>
                {retry ? (
                  <span className="flex items-center gap-2">
                    <AttemptLink attemptId={retry.id} />
                    <AttemptStatusBadge attempt={retry} />
                  </span>
                ) : (
                  <span className="text-muted-foreground">none</span>
                )}
              </TableCell>
            </TableRow>
          );
        })}
      </TableBody>
    </Table>
  );
}

function AttemptLink({ attemptId }: { attemptId: string }) {
  return (
    <a
      className="font-mono text-xs hover:underline"
      href={attemptHref(attemptId)}
    >
      {attemptId.slice(0, 8)}
    </a>
  );
}

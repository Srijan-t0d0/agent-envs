import { Terminal } from "lucide-react";

import type { GradeDifference, TrialDetail } from "@/client/types.gen.ts";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { ErrorBlock } from "@/entities/ErrorBlock.tsx";
import { previewJson } from "@/entities/json.ts";
import { Disclosure } from "@/shared/Disclosure.tsx";
import { Notice } from "@/shared/Notices.tsx";

type GradeReportProps = {
  trial: TrialDetail;
  differences: GradeDifference[];
  gradeGap: string | null;
};

export function GradeReport({
  trial,
  differences,
  gradeGap,
}: GradeReportProps) {
  const rewards = Object.entries(trial.rewards ?? {});
  return (
    <div className="space-y-6 text-sm">
      {rewards.length === 0 ? (
        <p>No reward was recorded.</p>
      ) : (
        <dl className="flex flex-wrap gap-x-8 gap-y-2">
          {rewards.map(([rewardName, reward]) => (
            <div key={rewardName}>
              <dt className="text-xs text-muted-foreground">
                {rewardName.replaceAll("_", " ")}
              </dt>
              <dd className="text-lg font-medium tabular-nums">
                {Number(reward.toFixed(2))}
              </dd>
            </div>
          ))}
        </dl>
      )}
      {differences.length > 0 && <DifferenceTable differences={differences} />}
      {gradeGap && <Notice>{gradeGap}</Notice>}
      {trial.exception && (
        <ErrorBlock
          title={trial.exception.type}
          text={trial.exception.message || "No message was recorded."}
        />
      )}
      {trial.verifier_output && (
        <Disclosure
          title="Grader output"
          Icon={Terminal}
          summary={previewJson(trial.verifier_output)}
          isOpenAtFirst={differences.length === 0}
        >
          <pre className="font-mono text-xs break-words whitespace-pre-wrap">
            {trial.verifier_output}
          </pre>
        </Disclosure>
      )}
    </div>
  );
}

function DifferenceTable({ differences }: { differences: GradeDifference[] }) {
  return (
    <div className="overflow-hidden rounded-lg border">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>What is wrong</TableHead>
            <TableHead>Wanted</TableHead>
            <TableHead>Actual</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {differences.map((difference) => (
            <TableRow key={`${difference.subject} ${difference.actual}`}>
              <TableCell className="font-medium whitespace-normal">
                {difference.subject}
              </TableCell>
              <TableCell className="font-mono text-xs whitespace-pre-wrap">
                {difference.wanted}
              </TableCell>
              <TableCell className="font-mono text-xs whitespace-pre-wrap text-bad">
                {difference.actual}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

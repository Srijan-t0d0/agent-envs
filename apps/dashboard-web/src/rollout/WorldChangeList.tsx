import { Table2 } from "lucide-react";

import type { WorldChange } from "@/client/types.gen.ts";
import { Badge } from "@/components/ui/badge";
import { previewJson } from "@/entities/json.ts";
import { JsonView } from "@/entities/JsonView.tsx";
import { Disclosure } from "@/shared/Disclosure.tsx";
import { SectionLabel } from "@/shared/Labels.tsx";
import { EmptyState } from "@/shared/Notices.tsx";

const CHANGE_LABELS: Record<WorldChange["kind"], string> = {
  added: "Row added",
  removed: "Row removed",
  changed: "Row changed",
};

/** What is different in the app's database after the run, surprises first. */
export function WorldChangeList({
  changes,
}: {
  changes: WorldChange[] | null;
}) {
  if (changes === null) {
    return (
      <EmptyState>
        No copy of the world before and after this run was found. Chatter runs
        save one in their attempts folder; pass that folder with --evidence.
      </EmptyState>
    );
  }
  if (changes.length === 0)
    return <EmptyState>The run changed nothing in the database.</EmptyState>;
  const surprisesFirst = [...changes].sort(
    (first, second) => Number(isSurprise(second)) - Number(isSurprise(first)),
  );
  return (
    <ul className="space-y-2">
      {surprisesFirst.map((change, changeIndex) => (
        <WorldChangeCard key={changeIndex} change={change} />
      ))}
    </ul>
  );
}

function isSurprise(change: WorldChange): boolean {
  return change.seen_in_passing_runs === false;
}

function WorldChangeCard({ change }: { change: WorldChange }) {
  const contents = change.kind === "removed" ? change.before : change.after;
  return (
    <li>
      <Disclosure
        title={<span className="font-mono">{change.table}</span>}
        Icon={Table2}
        summary={`${CHANGE_LABELS[change.kind]}. ${previewJson(contents)}`}
        aside={
          isSurprise(change) && (
            <Badge className="bg-warn/14 text-warn">
              No passing run touched this table
            </Badge>
          )
        }
        isOpenAtFirst={isSurprise(change)}
        className={isSurprise(change) ? "border-warn/50 bg-warn/6" : undefined}
      >
        {change.has_contents ? (
          <div className="space-y-4">
            {change.kind !== "added" && (
              <RowContents title="Before" row={change.before} />
            )}
            {change.kind !== "removed" && (
              <RowContents title="After" row={change.after} />
            )}
          </div>
        ) : (
          <p className="text-xs">
            {CHANGE_LABELS[change.kind]}. Only a fingerprint of this row was
            saved, not its contents.
          </p>
        )}
      </Disclosure>
    </li>
  );
}

function RowContents({
  title,
  row,
}: {
  title: string;
  row: WorldChange["after"];
}) {
  return (
    <div className="space-y-2">
      <SectionLabel>{title}</SectionLabel>
      <JsonView value={row} />
    </div>
  );
}

import { type ReactNode, useState } from "react";

import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatDuration } from "@/lib/format.ts";

import { UsageLine } from "./UsageLine.tsx";

export type UsageColumn = {
  title: string;
  format: (value: number) => string;
};

export type UsageCell = {
  values: (number | null)[];
  /** The amount at the top edge of the line. */
  top: number;
  /** Below the peak, such as the size of the machine. */
  note?: string;
};

export type UsageRow = {
  name: string;
  description?: ReactNode;
  /** One for each column, or null where nothing was measured. */
  cells: (UsageCell | null)[];
  /** Under the last heading, if the table has one. */
  ending?: ReactNode;
};

type UsageTableProps = {
  heading: string;
  columns: UsageColumn[];
  endingHeading?: string;
  rows: UsageRow[];
  /** When the values were measured. */
  seconds: number[];
  lastSecond: number;
};

/** Amounts over time: a row for each thing, a column for each amount. Pointing at a
 * line shows every value of that moment in place of the peaks. */
export function UsageTable({
  heading,
  columns,
  endingHeading,
  rows,
  seconds,
  lastSecond,
}: UsageTableProps) {
  const [pointedSecond, setPointedSecond] = useState<number | null>(null);
  const pointedIndex =
    pointedSecond === null ? null : findNearest(seconds, pointedSecond);
  const moment =
    pointedIndex === null
      ? "Peak"
      : `At ${formatDuration(seconds[pointedIndex])}`;
  return (
    <Table className="min-w-160 table-fixed">
      <colgroup>
        <col className="w-36" />
        {columns.map(({ title }) => (
          <col key={title} />
        ))}
        {endingHeading && <col className="w-32" />}
      </colgroup>
      <TableHeader>
        <TableRow>
          <TableHead>{heading}</TableHead>
          {columns.map(({ title }) => (
            <TableHead key={title}>
              <span className="flex justify-between gap-2">
                {title}
                <span className="font-normal text-muted-foreground tabular-nums">
                  {moment}
                </span>
              </span>
            </TableHead>
          ))}
          {endingHeading && <TableHead>{endingHeading}</TableHead>}
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map(({ name, description, cells, ending }) => (
          <TableRow key={name}>
            <TableCell>
              <div className="truncate font-medium" title={name}>
                {name}
              </div>
              <div className="text-xs text-muted-foreground">{description}</div>
            </TableCell>
            {columns.map(({ title, format }, index) => {
              const cell = cells[index];
              return (
                <TableCell key={title}>
                  {cell ? (
                    <div className="flex items-center gap-3">
                      <div className="min-w-0 flex-1">
                        <UsageLine
                          name={`${title}, ${name}`}
                          seconds={seconds}
                          values={cell.values}
                          top={cell.top}
                          lastSecond={lastSecond}
                          pointedIndex={pointedIndex}
                          onPoint={setPointedSecond}
                        />
                      </div>
                      <Amount
                        cell={cell}
                        pointedIndex={pointedIndex}
                        format={format}
                      />
                    </div>
                  ) : (
                    <span className="text-xs text-muted-foreground">
                      not measured
                    </span>
                  )}
                </TableCell>
              );
            })}
            {endingHeading && <TableCell>{ending}</TableCell>}
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

type AmountProps = {
  cell: UsageCell;
  pointedIndex: number | null;
  format: (value: number) => string;
};

/** As wide for every value, so that the lines beside it do not move. */
function Amount({ cell, pointedIndex, format }: AmountProps) {
  const value =
    pointedIndex === null ? findPeak(cell.values) : cell.values[pointedIndex];
  return (
    <div className="w-20 shrink-0 text-right tabular-nums">
      <div className="font-medium">{value === null ? "–" : format(value)}</div>
      <div className="text-xs text-muted-foreground">{cell.note}</div>
    </div>
  );
}

/** Null if nothing was measured. */
export function findPeak(values: (number | null)[]): number | null {
  const known = values.filter((value) => value !== null);
  return known.length === 0 ? null : Math.max(...known);
}

function findNearest(seconds: number[], second: number): number {
  let nearest = 0;
  seconds.forEach((each, index) => {
    if (Math.abs(each - second) < Math.abs(seconds[nearest] - second))
      nearest = index;
  });
  return nearest;
}

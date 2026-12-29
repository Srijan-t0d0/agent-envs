import type { PointerEvent } from "react";

import { toPercent } from "./timeAxis.ts";

/** Of the drawing. Browsers draw numbers as large as a memory's bytes wrongly. */
const HEIGHT = 100;

type UsageLineProps = {
  name: string;
  seconds: number[];
  values: (number | null)[];
  /** The top edge: the machine's size, or the peak if that is not known. */
  top: number;
  lastSecond: number;
  pointedIndex: number | null;
  onPoint: (second: number | null) => void;
};

/** One amount over the job's time, against the size of the machine. */
export function UsageLine({
  name,
  seconds,
  values,
  top,
  lastSecond,
  pointedIndex,
  onPoint,
}: UsageLineProps) {
  const pointAt = (event: PointerEvent) => {
    const { left, width } = event.currentTarget.getBoundingClientRect();
    onPoint(((event.clientX - left) / width) * lastSecond);
  };
  const pointedValue = pointedIndex === null ? null : values[pointedIndex];
  const runs = splitAtGaps(seconds, values);
  return (
    <div
      className="relative h-10 border-t border-b"
      onPointerMove={pointAt}
      onPointerLeave={() => onPoint(null)}
    >
      <svg
        role="img"
        aria-label={name}
        viewBox={`0 0 ${lastSecond} ${HEIGHT}`}
        preserveAspectRatio="none"
        className="absolute inset-0 size-full"
      >
        {runs.map((run) => {
          const line = run
            .map(
              ({ second, value }) => `${second},${(1 - value / top) * HEIGHT}`,
            )
            .join(" L");
          const [first, last] = [run[0].second, run[run.length - 1].second];
          return (
            <g key={first}>
              <path
                d={`M${first},${HEIGHT} L${line} L${last},${HEIGHT} Z`}
                className="fill-series/12"
              />
              <path
                d={`M${line}`}
                vectorEffect="non-scaling-stroke"
                strokeLinejoin="round"
                className="fill-none stroke-series stroke-[1.5]"
              />
            </g>
          );
        })}
      </svg>
      {pointedIndex !== null && (
        <span
          className="pointer-events-none absolute inset-y-0 border-l border-muted-foreground"
          style={{ left: toPercent(seconds[pointedIndex], lastSecond) }}
        >
          {pointedValue !== null && (
            <span
              className="absolute size-2 -translate-x-1/2 -translate-y-1/2 rounded-full bg-series ring-2 ring-background"
              style={{ top: toPercent(top - pointedValue, top) }}
            />
          )}
        </span>
      )}
    </div>
  );
}

type Point = { second: number; value: number };

/** No line is drawn over a moment that was not measured. */
function splitAtGaps(seconds: number[], values: (number | null)[]): Point[][] {
  const runs: Point[][] = [];
  let run: Point[] = [];
  values.forEach((value, index) => {
    if (value === null) {
      run = [];
      return;
    }
    if (run.length === 0) runs.push(run);
    run.push({ second: seconds[index], value });
  });
  return runs;
}

import type { PointerEvent } from "react";

import type { StepUsage } from "@/client/types.gen.ts";
import { formatDuration } from "@/lib/format.ts";

type UsagePoint = { seconds: number; value: number };

type UsageChartProps = {
  title: string;
  points: UsagePoint[];
  formatValue: (value: number) => string;
  stepUsages: StepUsage[];
  selectedStep: number | undefined;
  onSelectStep: (stepNumber: number) => void;
  /** Shared by the charts, so that pointing at one reads the same moment in all. */
  hoveredIndex: number | null;
  onHover: (index: number | null) => void;
};

const HEIGHT = 100;
const WIDTH = 100;

/**
 * One amount over time, from zero up to its peak, divided into the agent's steps.
 * The line above the plot gives the peak, or the moment under the pointer.
 */
export function UsageChart({
  title,
  points,
  formatValue,
  stepUsages,
  selectedStep,
  onSelectStep,
  hoveredIndex,
  onHover,
}: UsageChartProps) {
  const peak = points.reduce((highest, point) =>
    point.value > highest.value ? point : highest,
  );
  const lastSecond = points[points.length - 1].seconds;
  const toX = (seconds: number) =>
    lastSecond > 0 ? Math.min(Math.max(seconds / lastSecond, 0), 1) * WIDTH : 0;
  const toY = (value: number) =>
    peak.value > 0 ? HEIGHT - (value / peak.value) * HEIGHT : HEIGHT;
  const line = points
    .map(({ seconds, value }) => `${toX(seconds)},${toY(value)}`)
    .join(" ");

  const hovered = hoveredIndex === null ? undefined : points[hoveredIndex];
  const shown = hovered ?? peak;
  const shownStep = stepUsages.find(
    (step) =>
      step.start_seconds <= shown.seconds && shown.seconds < step.end_seconds,
  );
  const handlePointerMove = (event: PointerEvent<HTMLDivElement>) => {
    const plot = event.currentTarget.getBoundingClientRect();
    const position = ((event.clientX - plot.left) / plot.width) * WIDTH;
    const distances = points.map(({ seconds }) =>
      Math.abs(toX(seconds) - position),
    );
    onHover(distances.indexOf(Math.min(...distances)));
  };

  return (
    <figure className="space-y-2">
      <figcaption className="flex items-baseline justify-between gap-2 text-xs text-muted-foreground">
        {title}
        <span className="tabular-nums">
          {!hovered && "peak "}
          <span className="font-medium text-foreground">
            {formatValue(shown.value)}
          </span>{" "}
          at {formatDuration(shown.seconds)}
          {shownStep && `, step ${shownStep.step}`}
        </span>
      </figcaption>
      <div
        className="relative h-32 border-b"
        onPointerMove={handlePointerMove}
        onPointerLeave={() => onHover(null)}
      >
        {stepUsages.map((step) => (
          <StepBand
            key={step.step}
            stepNumber={step.step}
            left={toX(step.start_seconds)}
            right={toX(step.end_seconds)}
            isSelected={step.step === selectedStep}
            onSelect={() => onSelectStep(step.step)}
          />
        ))}
        {/* The strip above the plot keeps the step numbers off the line. */}
        <div className="pointer-events-none absolute inset-x-0 top-4 bottom-0">
          <svg
            role="img"
            aria-label={`${title}: peak ${formatValue(peak.value)}`}
            viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
            preserveAspectRatio="none"
            className="absolute inset-0 size-full overflow-visible"
          >
            <polygon
              points={`0,${HEIGHT} ${line} ${WIDTH},${HEIGHT}`}
              className="fill-series/10"
            />
            <polyline
              points={line}
              vectorEffect="non-scaling-stroke"
              className="fill-none stroke-series stroke-2"
            />
          </svg>
          {hovered && (
            <span
              aria-hidden
              className="absolute inset-y-0 w-px bg-muted-foreground/50"
              style={{ left: `${toX(hovered.seconds)}%` }}
            />
          )}
          <span
            aria-hidden
            className="absolute size-2 -translate-1/2 rounded-full bg-series ring-2 ring-background"
            style={{
              left: `${toX(shown.seconds)}%`,
              top: `${toY(shown.value)}%`,
            }}
          />
        </div>
      </div>
      <div className="flex justify-between text-xs text-muted-foreground tabular-nums">
        <span>start</span>
        <span>{formatDuration(lastSecond)}</span>
      </div>
    </figure>
  );
}

const NARROWEST_LABELLED_BAND = 2; // percent of the chart

/** For the mouse only: the table under the charts selects steps by keyboard. */
function StepBand({
  stepNumber,
  left,
  right,
  isSelected,
  onSelect,
}: {
  stepNumber: number;
  left: number;
  right: number;
  isSelected: boolean;
  onSelect: () => void;
}) {
  const width = right - left;
  return (
    <div
      aria-hidden
      title={`Step ${stepNumber}`}
      onClick={onSelect}
      className={`absolute inset-y-0 cursor-pointer overflow-hidden border-l pl-1 text-xs text-muted-foreground hover:bg-muted ${isSelected ? "bg-focus/12" : ""}`}
      style={{ left: `${left}%`, width: `${width}%` }}
    >
      {width >= NARROWEST_LABELLED_BAND && stepNumber}
    </div>
  );
}

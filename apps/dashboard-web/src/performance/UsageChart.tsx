import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceArea,
  ReferenceDot,
  XAxis,
  YAxis,
} from "recharts";

import type { StepUsage } from "@/client/types.gen.ts";
import {
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
} from "@/components/ui/chart";
import { formatDuration, formatMoment } from "@/lib/format.ts";

import { amountTicks, timeTicks } from "./axisTicks.ts";

type UsagePoint = { seconds: number; value: number };

type UsageChartProps = {
  title: string;
  points: UsagePoint[];
  formatValue: (value: number) => string;
  stepUsages: StepUsage[];
  selectedStep: number | undefined;
  onSelectStep: (stepNumber: number) => void;
};

/** Charts with the same id show their tooltips at the same moment. */
const SHARED_HOVER_ID = "resource-usage";
const MOST_TIME_GAPS = 8;
const NARROWEST_LABELLED_STEP = 0.02; // share of the run

/** One amount over time, divided into the agent's steps. */
export function UsageChart({
  title,
  points,
  formatValue,
  stepUsages,
  selectedStep,
  onSelectStep,
}: UsageChartProps) {
  const peak = points.reduce((highest, point) =>
    point.value > highest.value ? point : highest,
  );
  const lastSecond = Math.max(points[points.length - 1].seconds, 1);
  const valueTicks = amountTicks(peak.value);

  const describeMoment = (seconds: number) => {
    const step = stepUsages.find(
      ({ start_seconds, end_seconds }) =>
        start_seconds <= seconds && seconds < end_seconds,
    );
    return `${formatDuration(seconds)}${step ? `, step ${step.step}` : ""}`;
  };

  return (
    <figure className="space-y-2">
      <figcaption className="flex items-baseline justify-between gap-2 text-xs text-muted-foreground">
        {title}
        <span className="tabular-nums">
          peak{" "}
          <span className="font-medium text-foreground">
            {formatValue(peak.value)}
          </span>{" "}
          at {describeMoment(peak.seconds)}
        </span>
      </figcaption>
      {/* A colour in the config would need an inline <style>, which the page's
          content policy blocks, so the marks take theirs from styles.css. */}
      <ChartContainer
        config={{ value: { label: title } }}
        className="aspect-auto h-48 w-full tabular-nums **:outline-none"
      >
        <AreaChart
          data={points}
          syncId={SHARED_HOVER_ID}
          accessibilityLayer={false} // its arrow keys already move between steps
          title={title}
          margin={{ top: 16, right: 16, bottom: 0, left: 0 }}
        >
          <CartesianGrid vertical={false} />
          <XAxis
            dataKey="seconds"
            type="number"
            domain={[0, lastSecond]}
            allowDataOverflow
            ticks={timeTicks(lastSecond, MOST_TIME_GAPS)}
            tickFormatter={formatMoment}
          />
          <YAxis
            width={80}
            domain={[0, valueTicks[valueTicks.length - 1]]}
            ticks={valueTicks}
            tickFormatter={(value) => keepOnOneLine(formatValue(value))}
            axisLine={false}
            tickLine={false}
          />
          {/* For the mouse only: the table below selects steps by keyboard. */}
          {stepUsages.map(({ step, start_seconds, end_seconds }) => (
            <ReferenceArea
              key={step}
              x1={start_seconds}
              x2={end_seconds}
              ifOverflow="hidden"
              fill="var(--focus)"
              fillOpacity={step === selectedStep ? 0.12 : 0}
              stroke="var(--border)"
              className="cursor-pointer"
              onClick={() => onSelectStep(step)}
              label={
                (end_seconds - start_seconds) / lastSecond >=
                NARROWEST_LABELLED_STEP
                  ? {
                      value: step,
                      position: "top",
                      fill: "var(--muted-foreground)",
                    }
                  : undefined
              }
            />
          ))}
          <ChartTooltip
            isAnimationActive={false}
            content={
              <ChartTooltipContent
                labelFormatter={(_, [hovered]) =>
                  describeMoment(hovered.payload.seconds)
                }
                formatter={(value) => (
                  <span className="text-sm font-medium">
                    {formatValue(Number(value))}
                  </span>
                )}
              />
            }
          />
          <Area
            dataKey="value"
            type="linear"
            stroke="var(--series)"
            strokeWidth={2}
            fill="var(--series)"
            fillOpacity={0.1}
            activeDot={{ r: 4 }}
            isAnimationActive={false}
            className="pointer-events-none"
          />
          <ReferenceDot
            x={peak.seconds}
            y={peak.value}
            r={4}
            fill="var(--series)"
            stroke="var(--background)"
            strokeWidth={2}
            className="pointer-events-none"
          />
        </AreaChart>
      </ChartContainer>
    </figure>
  );
}

/** The axis breaks a label at an ordinary space. */
function keepOnOneLine(label: string): string {
  return label.replaceAll(" ", "\u00a0");
}

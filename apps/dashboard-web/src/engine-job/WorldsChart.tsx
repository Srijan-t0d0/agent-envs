import { Area, AreaChart, CartesianGrid, XAxis, YAxis } from "recharts";

import type { WorldCount } from "@/client/types.gen.ts";
import {
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
} from "@/components/ui/chart";
import { formatDuration, formatMoment } from "@/lib/format.ts";
import { amountTicks } from "@/performance/axisTicks.ts";

import { jobTimeTicks, LABEL_WIDTH_PX, RIGHT_MARGIN_PX } from "./timeAxis.ts";

const LOWEST_TOP = 5; // below this, the axis would divide whole worlds

const NARROWEST_COUNT = 1 / 1000; // share of the time axis, under two pixels

type WorldsChartProps = { worlds: WorldCount[]; lastSecond: number };

/** How many worlds ran and how many attempts waited, at each moment. */
export function WorldsChart({ worlds, lastSecond }: WorldsChartProps) {
  const most = Math.max(
    ...worlds.map(({ running, waiting }) => running + waiting),
  );
  const countTicks = amountTicks(Math.max(most, LOWEST_TOP));
  return (
    <ChartContainer
      config={{ running: { label: "Running" }, waiting: { label: "Waiting" } }}
      className="aspect-auto h-64 w-full tabular-nums"
    >
      <AreaChart
        data={hideShortDips(worlds, lastSecond)}
        margin={{ top: 8, right: RIGHT_MARGIN_PX, bottom: 0, left: 0 }}
      >
        <CartesianGrid vertical={false} />
        <XAxis
          dataKey="seconds"
          type="number"
          domain={[0, lastSecond]}
          ticks={jobTimeTicks(lastSecond)}
          tickFormatter={formatMoment}
        />
        <YAxis
          width={LABEL_WIDTH_PX}
          domain={[0, countTicks[countTicks.length - 1]]}
          ticks={countTicks}
          axisLine={false}
          tickLine={false}
        />
        <ChartTooltip
          isAnimationActive={false}
          content={
            <ChartTooltipContent
              labelFormatter={(_, [hovered]) =>
                `After ${formatDuration(hovered.payload.seconds)}`
              }
            />
          }
        />
        <Area
          dataKey="running"
          stackId="worlds"
          type="stepAfter"
          stroke="var(--series)"
          strokeWidth={2}
          fill="var(--series)"
          fillOpacity={0.35}
          isAnimationActive={false}
        />
        <Area
          dataKey="waiting"
          stackId="worlds"
          type="stepAfter"
          stroke="none"
          fill="var(--stage-queue)"
          fillOpacity={0.7}
          isAnimationActive={false}
        />
      </AreaChart>
    </ChartContainer>
  );
}

/** A place stays empty for a moment between two attempts. As a line of notches, that
 * would look like something went wrong. A dip is hidden only if more worlds ran just
 * before it and just after it, so a quick rise or fall stays. */
function hideShortDips(worlds: WorldCount[], lastSecond: number): WorldCount[] {
  const narrowest = lastSecond * NARROWEST_COUNT;
  return worlds.filter(({ seconds, running }, index) => {
    const isHigher = (other: WorldCount) =>
      other.running > running && Math.abs(other.seconds - seconds) < narrowest;
    return !(
      (worlds[index - 1]?.running > running ||
        worlds.slice(0, index).some(isHigher)) &&
      worlds.slice(index + 1).some(isHigher)
    );
  });
}

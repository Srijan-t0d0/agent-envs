import { memo, type PointerEvent, useState } from "react";

import type { AttemptBars, AttemptSummary } from "@/client/types.gen.ts";
import { ATTEMPT_STATUSES, isUnfinished } from "@/engine/attemptStatus.ts";
import { formatMoment } from "@/lib/format.ts";
import { attemptHref } from "@/lib/route.ts";
import { toPercent } from "@/performance/axisTicks.ts";

import { AttemptBarCard } from "./AttemptBarCard.tsx";
import { STAGE_COLORS } from "./stageStyle.ts";
import { jobTimeTicks, LABEL_WIDTH_PX, RIGHT_MARGIN_PX } from "./timeAxis.ts";

const MOST_TALL_ROWS = 40;

type AttemptWaterfallProps = {
  waterfall: AttemptBars[];
  attempts: AttemptSummary[];
  lastSecond: number;
};

type PointedAttempt = { attemptId: string; x: number; y: number };

/** Every attempt as a row, on the same time axis as the chart of worlds. */
export function AttemptWaterfall({
  waterfall,
  attempts,
  lastSecond,
}: AttemptWaterfallProps) {
  const [pointed, setPointed] = useState<PointedAttempt | null>(null);
  const attemptsById = new Map(attempts.map((each) => [each.id, each]));
  const ticks = jobTimeTicks(lastSecond);
  const pointedAttempt = pointed && attemptsById.get(pointed.attemptId);

  const pointAt = (event: PointerEvent) => {
    const row = (event.target as Element).closest<HTMLElement>(
      "[data-attempt]",
    );
    setPointed(
      row?.dataset.attempt
        ? {
            attemptId: row.dataset.attempt,
            x: event.clientX,
            y: event.clientY,
          }
        : null,
    );
  };

  return (
    <div style={{ paddingRight: RIGHT_MARGIN_PX }}>
      <div
        className="relative"
        onPointerMove={pointAt}
        onPointerLeave={() => setPointed(null)}
        onFocus={(event) => {
          const { attempt } = event.target.dataset;
          const { left, bottom } = event.target.getBoundingClientRect();
          if (attempt && event.target.matches(":focus-visible"))
            setPointed({ attemptId: attempt, x: left, y: bottom });
        }}
        onBlur={() => setPointed(null)}
      >
        <div
          aria-hidden
          className="absolute inset-y-0 right-0"
          style={{ left: LABEL_WIDTH_PX }}
        >
          {ticks.map((second) => (
            <span
              key={second}
              className="absolute inset-y-0 border-l"
              style={{ left: toPercent(second, lastSecond) }}
            />
          ))}
        </div>
        <ol className="relative">
          {waterfall.map((bars) => {
            const attempt = attemptsById.get(bars.attempt_id);
            return (
              attempt && (
                <WaterfallRow
                  key={bars.attempt_id}
                  bars={bars}
                  attempt={attempt}
                  lastSecond={lastSecond}
                  isTall={waterfall.length <= MOST_TALL_ROWS}
                />
              )
            );
          })}
        </ol>
        <div
          aria-hidden
          className="relative h-6 border-t text-xs text-muted-foreground tabular-nums"
          style={{ marginLeft: LABEL_WIDTH_PX }}
        >
          {ticks.map((second) => (
            <span
              key={second}
              className="absolute top-2 -translate-x-1/2 whitespace-nowrap"
              style={{ left: toPercent(second, lastSecond) }}
            >
              {formatMoment(second)}
            </span>
          ))}
        </div>
      </div>
      {pointed && pointedAttempt && (
        <AttemptBarCard
          attempt={pointedAttempt}
          stages={
            waterfall.find(({ attempt_id }) => attempt_id === pointed.attemptId)
              ?.stages ?? []
          }
          x={pointed.x}
          y={pointed.y}
        />
      )}
    </div>
  );
}

type WaterfallRowProps = {
  bars: AttemptBars;
  attempt: AttemptSummary;
  lastSecond: number;
  isTall: boolean;
};

/** Kept as it is while the pointer moves over a hundred of them. */
const WaterfallRow = memo(function WaterfallRow({
  bars,
  attempt,
  lastSecond,
  isTall,
}: WaterfallRowProps) {
  const { label } = ATTEMPT_STATUSES[attempt.status];
  return (
    <li>
      <a
        href={attemptHref(attempt.id)}
        data-attempt={attempt.id}
        aria-label={`${attempt.task} ${attempt.id.slice(0, 8)}, ${label}`}
        className={`flex items-center rounded-xs outline-none hover:bg-muted focus-visible:bg-muted focus-visible:ring-2 focus-visible:ring-focus ${isTall ? "h-6 text-xs" : "h-3 text-[10px]"}`}
      >
        <span
          className="flex shrink-0 items-center gap-1 pl-1 font-mono leading-none text-muted-foreground"
          style={{ width: LABEL_WIDTH_PX }}
        >
          <StatusMark attempt={attempt} />
          {attempt.id.slice(0, 8)}
        </span>
        <span className="relative h-2/3 min-w-0 flex-1">
          {bars.stages.map(({ stage, start_seconds, seconds, has_ended }) => (
            <span
              key={stage}
              className={`absolute inset-y-0 min-w-px border-r border-background ${STAGE_COLORS[stage]} ${has_ended ? "" : "rounded-r-sm"}`}
              style={{
                left: toPercent(start_seconds, lastSecond),
                width: toPercent(seconds, lastSecond),
              }}
            />
          ))}
        </span>
      </a>
    </li>
  );
});

/** Only what needs a look has a sign, so that it stands out among a hundred rows. */
function StatusMark({ attempt }: { attempt: AttemptSummary }) {
  const { status } = attempt;
  const [sign, color] = isUnfinished(status)
    ? status === "running"
      ? ["●", "text-series"]
      : ["", ""]
    : status === "succeeded"
      ? ["✓", "text-good"]
      : status === "task_failed"
        ? ["✕", "text-bad"]
        : status === "cancelled"
          ? ["–", ""]
          : ["!", "font-bold text-warn"];
  return (
    <span aria-hidden className={`w-3 text-center font-sans ${color}`}>
      {sign}
    </span>
  );
}

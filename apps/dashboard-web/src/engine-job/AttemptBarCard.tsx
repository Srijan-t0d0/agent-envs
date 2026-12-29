import type { AttemptSummary, StageBar } from "@/client/types.gen.ts";
import { AttemptStatusBadge } from "@/engine/AttemptStatusBadge.tsx";
import { formatDuration } from "@/lib/format.ts";

import { ColorKey } from "./ColorLegend.tsx";
import { STAGE_COLORS } from "./stageStyle.ts";

const WIDTH_PX = 256;
const HEIGHT_PX = 220;
const DISTANCE_PX = 16;

type AttemptBarCardProps = {
  attempt: AttemptSummary;
  stages: StageBar[];
  x: number;
  y: number;
};

/** The details of one row of the waterfall, beside the pointer. */
export function AttemptBarCard({ attempt, stages, x, y }: AttemptBarCardProps) {
  const isNearRight = x + DISTANCE_PX + WIDTH_PX > window.innerWidth;
  return (
    <div
      role="tooltip"
      className="pointer-events-none fixed z-50 space-y-2 rounded-lg border bg-popover p-3 text-xs shadow-xl"
      style={{
        width: WIDTH_PX,
        left: isNearRight ? x - DISTANCE_PX - WIDTH_PX : x + DISTANCE_PX,
        top: Math.max(
          0,
          Math.min(y + DISTANCE_PX, window.innerHeight - HEIGHT_PX),
        ),
      }}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="truncate font-medium">{attempt.task}</span>
        <AttemptStatusBadge attempt={attempt} />
      </div>
      <dl className="space-y-1">
        {stages.map(({ stage, seconds, has_ended }) => (
          <div key={stage} className="flex justify-between gap-4">
            <dt className="text-muted-foreground">
              <ColorKey color={STAGE_COLORS[stage]}>{stage}</ColorKey>
            </dt>
            <dd className="font-medium tabular-nums">
              {formatDuration(seconds)}
              {!has_ended && " so far"}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

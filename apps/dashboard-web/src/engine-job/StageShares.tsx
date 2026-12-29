import type { AttemptStage, StageTotal } from "@/client/types.gen.ts";
import { formatDuration, formatShare } from "@/lib/format.ts";

import { STAGE_COLORS } from "./stageStyle.ts";

const NARROWEST_LABELLED = 0.05; // share of the bar

/** Which stages all the finished attempts together spent their time in. */
export function StageShares({ stages }: { stages: StageTotal[] }) {
  return (
    <ul className="flex h-8 gap-px">
      {stages.map(({ stage, seconds, share }) => (
        <li
          key={stage}
          aria-label={`${stage}: ${formatShare(share)}`}
          title={`${stage}: ${formatShare(share)}, ${formatDuration(seconds)} of all attempts together`}
          className={`flex min-w-px items-center overflow-hidden rounded text-xs font-medium ${STAGE_COLORS[stage]} ${textColorOn(stage)}`}
          style={{ flexGrow: share, flexBasis: 0 }}
        >
          {share >= NARROWEST_LABELLED && (
            <span className="pl-2">{formatShare(share)}</span>
          )}
        </li>
      ))}
    </ul>
  );
}

function textColorOn(stage: AttemptStage): string {
  return stage === "Start world" ? "text-white dark:text-black" : "text-black";
}

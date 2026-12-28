import type { ReactNode } from "react";

import type {
  AttemptTimeline as Timeline,
  TimelineStage,
  TimeSpan,
} from "@/client/types.gen.ts";
import { Badge } from "@/components/ui/badge";
import { formatDuration } from "@/lib/format.ts";

import { PodStartTable } from "./PodStartTable.tsx";
import { NotRecorded } from "./ReportSection.tsx";

type AttemptTimelineProps = { timeline: Timeline; isFinished: boolean };

/** An engine attempt's stages and steps, each where it happened. */
export function AttemptTimeline({
  timeline,
  isFinished,
}: AttemptTimelineProps) {
  const { stages, pods, has_steps, saves_turns } = timeline;
  if (stages.length === 0)
    return <NotRecorded>No times were saved for this attempt.</NotRecorded>;
  const lengthSeconds = timeline.total_seconds ?? findLastMoment(stages);
  return (
    <div className="space-y-4">
      {isFinished && !has_steps && (
        <NotRecorded>
          This attempt is from before steps were saved, so only its stages are
          known. “Grade” includes the clean-up.
        </NotRecorded>
      )}
      <table className="w-full table-fixed text-sm">
        <colgroup>
          <col className="w-40 sm:w-56" />
          <col className="w-20" />
          <col />
        </colgroup>
        {stages.map((stage) => (
          <StageRows
            key={stage.name}
            stage={stage}
            lengthSeconds={lengthSeconds}
          />
        ))}
      </table>
      <p className="text-xs text-muted-foreground">
        The bars start when the engine took the attempt from the queue
        {timeline.total_seconds !== null &&
          ` and cover ${formatDuration(timeline.total_seconds)}`}
        . “Agent works” is from its first turn to its last. Striped time is not
        covered by any step.
        {!saves_turns &&
          " This agent is a script and saves no turns, so its whole program counts as “Agent works”, with the start of it."}
      </p>
      {pods.length > 0 && <PodStartTable pods={pods} />}
    </div>
  );
}

type StageRowsProps = { stage: TimelineStage; lengthSeconds: number };

function StageRows({ stage, lengthSeconds }: StageRowsProps) {
  const { name, start_seconds, seconds, steps, unmeasured } = stage;
  if (name === "Queue") {
    return (
      <tbody>
        <TimeRow name={name} seconds={seconds}>
          <span className="text-xs text-muted-foreground">
            {seconds === null ? "still waiting" : "before the bars start"}
          </span>
        </TimeRow>
      </tbody>
    );
  }
  return (
    <tbody>
      <TimeRow name={name} seconds={seconds}>
        {seconds === null ? (
          <span className="text-xs text-muted-foreground">
            not finished; what has ended is below
          </span>
        ) : (
          <Track
            spans={[{ start_seconds, seconds }]}
            lengthSeconds={lengthSeconds}
            className="bg-series/30"
          />
        )}
      </TimeRow>
      {steps.map((step) => (
        <TimeRow
          key={step.name}
          name={step.name}
          note={
            <>
              {step.is_longest && <Badge variant="secondary">Longest</Badge>}
              {step.has_failed && <Badge variant="destructive">Failed</Badge>}
            </>
          }
          seconds={step.seconds}
          isPart
        >
          <Track
            spans={step.spans}
            lengthSeconds={lengthSeconds}
            className={step.is_longest ? "bg-warn" : "bg-series"}
          />
        </TimeRow>
      ))}
      {!!stage.unmeasured_seconds && (
        <TimeRow name="Not measured" seconds={stage.unmeasured_seconds} isPart>
          <Track
            spans={unmeasured}
            lengthSeconds={lengthSeconds}
            className="bg-[repeating-linear-gradient(45deg,var(--muted-foreground)_0_1px,transparent_1px_4px)]"
          />
        </TimeRow>
      )}
    </tbody>
  );
}

type TimeRowProps = {
  name: string;
  note?: ReactNode;
  seconds: number | null;
  isPart?: boolean;
  children: ReactNode;
};

function TimeRow({ name, note, seconds, isPart, children }: TimeRowProps) {
  return (
    <tr>
      <th
        scope="row"
        className={`py-1 text-left ${isPart ? "pl-4 font-normal text-muted-foreground" : "font-medium"}`}
      >
        <span className="flex flex-wrap items-center gap-x-2">
          {name}
          {note}
        </span>
      </th>
      <td className="pr-3 text-right whitespace-nowrap tabular-nums">
        {formatDuration(seconds)}
      </td>
      <td>{children}</td>
    </tr>
  );
}

type TrackProps = {
  spans: TimeSpan[];
  lengthSeconds: number;
  className: string;
};

/** The whole attempt from left to right, filled where this took place. */
function Track({ spans, lengthSeconds, className }: TrackProps) {
  const toPercent = (seconds: number) => `${(seconds / lengthSeconds) * 100}%`;
  return (
    <span className="relative block h-3 overflow-hidden bg-muted/50">
      {spans.map(({ start_seconds, seconds }) => (
        <span
          key={start_seconds}
          title={`${formatDuration(seconds)}, ${formatDuration(start_seconds)} after the start`}
          className={`absolute inset-y-0 min-w-px ${className}`}
          style={{ left: toPercent(start_seconds), width: toPercent(seconds) }}
        />
      ))}
    </span>
  );
}

/** Where the bars of a running attempt end: at the last thing known to have ended. */
function findLastMoment(stages: TimelineStage[]): number {
  const ends = stages.flatMap(({ start_seconds, seconds, steps }) => [
    start_seconds + (seconds ?? 0),
    ...steps
      .flatMap(({ spans }) => spans)
      .map((span) => span.start_seconds + span.seconds),
  ]);
  return Math.max(...ends, 1);
}

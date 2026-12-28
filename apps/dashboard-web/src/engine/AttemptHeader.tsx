import type { AttemptDetail } from "@/client/types.gen.ts";
import { ErrorBlock } from "@/entities/ErrorBlock.tsx";
import { formatCost, formatDuration, formatTime } from "@/lib/format.ts";
import { attemptHref } from "@/lib/route.ts";
import { Muted } from "@/shared/Labels.tsx";

import { AttemptActions } from "./AttemptActions.tsx";
import { describeActor, measureDuration } from "./attemptFacts.ts";
import { ATTEMPT_STATUSES } from "./attemptStatus.ts";
import { AttemptStatusBadge } from "./AttemptStatusBadge.tsx";

type AttemptHeaderProps = { attempt: AttemptDetail; onChange: () => void };

/** How the attempt ended, and whose failure that is. */
export function AttemptHeader({ attempt, onChange }: AttemptHeaderProps) {
  const { meaning } = ATTEMPT_STATUSES[attempt.status];
  const duration = measureDuration(attempt);
  const facts = [
    [attempt.agent, describeActor(attempt)].filter(Boolean).join(", "),
    attempt.started_at && `started ${formatTime(attempt.started_at)}`,
    duration !== null &&
      `${attempt.status === "running" ? "running for" : "took"} ${formatDuration(duration)}`,
    attempt.cost_usd !== null && `cost ${formatCost(attempt.cost_usd)}`,
    attempt.reward !== null && `reward ${attempt.reward}`,
  ].filter(Boolean);
  return (
    <section
      aria-label="Outcome"
      className="shrink-0 space-y-2 border-b px-4 py-3"
    >
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <h1 className="text-base font-semibold">{attempt.task}</h1>
        <AttemptStatusBadge attempt={attempt} />
        <Muted>{facts.join(" · ")}</Muted>
        {attempt.retry_of && (
          <a className="text-xs underline" href={attemptHref(attempt.retry_of)}>
            retry of {attempt.retry_of.slice(0, 8)}
          </a>
        )}
        <span className="ml-auto">
          <AttemptActions
            attempt={attempt}
            onCancelled={onChange}
            onRetried={(newAttemptId) => {
              window.location.hash = attemptHref(newAttemptId);
            }}
          />
        </span>
      </div>
      {meaning && <p className="text-sm text-muted-foreground">{meaning}</p>}
      {attempt.problem && (
        <ErrorBlock title="What the engine recorded" text={attempt.problem} />
      )}
      {attempt.leftovers.length > 0 && (
        <ErrorBlock
          title="Not stopped or removed"
          text={attempt.leftovers.join("\n")}
        />
      )}
    </section>
  );
}

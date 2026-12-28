import type { QueueOverview } from "@/client/types.gen.ts";
import { attemptHref } from "@/lib/route.ts";
import { countOf } from "@/lib/format.ts";
import { Notice } from "@/shared/Notices.tsx";

import { EngineCommand } from "./EngineCommand.tsx";

/** Why the queue does not move, and which command gets it going again. */
export function QueueNotices({ root, attempts }: QueueOverview) {
  const queued = attempts.filter(({ status }) => status === "queued");
  const isRunning = attempts.some(({ status }) => status === "running");
  const unresolved = attempts.filter(
    ({ status }) => status === "needs_attention",
  );
  if (unresolved.length > 0) {
    return (
      <Notice>
        <div className="min-w-0 space-y-2">
          <p>
            Unless it runs with --max-stuck, the engine starts nothing new until
            somebody has looked at{" "}
            {unresolved.map(({ id, task }) => (
              <a key={id} href={attemptHref(id)}>
                {task}
              </a>
            ))}
            . Check that nothing of it still runs, then:
          </p>
          <EngineCommand
            root={root}
            command={`reconcile ${unresolved[0].id}`}
          />
        </div>
      </Notice>
    );
  }
  if (queued.length === 0 || isRunning) return null;
  return (
    <Notice>
      <div className="min-w-0 space-y-2">
        <p>
          {countOf(queued.length, "attempt")} queued, and nothing is running.
          This page only queues work. Start the engine in a terminal:
        </p>
        <EngineCommand root={root} command="run --max-running 1" />
      </div>
    </Notice>
  );
}

import { listRunning } from "@/client/sdk.gen.ts";
import type { LiveRollout } from "@/client/types.gen.ts";
import {
  countOf,
  formatCost,
  formatCount,
  formatDuration,
} from "@/lib/format.ts";
import { rolloutHref } from "@/lib/route.ts";
import { useRequest } from "@/lib/useRequest.ts";
import { TrialStatusBadge } from "@/shared/StatusBadges.tsx";

/** What is running right now, in any job. Shows nothing when all is quiet. */
export function LiveRollouts() {
  const { body: rollouts } = useRequest("running", () => listRunning(), {
    isLive: true,
  });
  if (!rollouts || rollouts.length === 0) return null;
  return (
    <section aria-label="Running now" className="space-y-2">
      <h2 className="text-base font-semibold">Running now</h2>
      <ul className="divide-y rounded-lg border">
        {rollouts.map((rollout) => (
          <LiveRolloutRow
            key={`${rollout.job_id}/${rollout.name}`}
            rollout={rollout}
          />
        ))}
      </ul>
    </section>
  );
}

function LiveRolloutRow({ rollout }: { rollout: LiveRollout }) {
  const { tokens } = rollout;
  const usage = [
    rollout.started_at &&
      formatDuration(
        Math.round((Date.now() - Date.parse(rollout.started_at)) / 1000),
      ),
    countOf(rollout.turns ?? 0, "turn"),
    tokens && `${formatCount(tokens.input + tokens.output)} tokens`,
    rollout.cost_usd !== null && formatCost(rollout.cost_usd),
  ].filter(Boolean);
  const latestTurn = Math.max(rollout.turns ?? 1, 1);
  return (
    <li className="flex items-center gap-4 px-3 py-2 text-sm">
      <span className="w-28 shrink-0">
        <TrialStatusBadge status={rollout.status} stage={rollout.stage} />
      </span>
      <div className="min-w-0 flex-1">
        <a
          className="font-medium hover:underline"
          href={rolloutHref(rollout.job_id, rollout.name, {
            stepNumber: latestTurn,
          })}
        >
          {rollout.task}
        </a>{" "}
        <span className="text-xs text-muted-foreground">
          {rollout.script ? `script: ${rollout.script}` : rollout.model}
        </span>
        <p className="truncate text-xs text-muted-foreground">
          {rollout.latest_message ?? "No turns yet"}
        </p>
      </div>
      <span className="shrink-0 text-xs text-muted-foreground tabular-nums">
        {usage.join(" · ")}
      </span>
    </li>
  );
}
